"""W18 local-only checks. Windows Python 3.11 -IB, fixed W15 Pilot children."""
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from unittest.mock import Mock, patch

BASE = Path("D:/hive-work/hx-resume-20261213/integration")
PACKETS = BASE / "ledger/overseer/packets"
TASK = PACKETS / "W18-LOCAL/a1"
WORK = BASE / "scaffold/workspace"
SCRIPT = WORK / "test_provider_settings.py"
ADAPTER = WORK / "provider_settings.py"
START = time.monotonic()
GROUPS = {"test": (("hold", "restart"), ("glass",)), "contract": (("contract",),), "security": (("security",),)}
GATES = {
    "decisions/OWNER_2026-12-12.md": "43b52da1807bd761f32a681b2b009d03f4aa85f2bc2b2f2a816a92007cf935cd",
    "decisions/D16.md": "77ce4c2118d3c945b4f3ae31b6f1bfef9624c8f488f485290e84c8232447c201",
    "scaffold/config/litellm.config.yaml": "5d5c24e5fec0395af696ce75e212bf461fd6f35c7667d296fa7d9509e9a64583",
}


def approved_launcher():
    launcher = WORK / "test_pantheon_desk.py"
    for path, digest in (
        (launcher, "4f5dca8c2327f529fe925bff5fbc070f536e3dcb10dc7f657e73418c718cbad5"),
        (WORK / "pantheon_desk.py", "8d4a0a9c1b5219cdac42dac66cdc1c64bf70927261337c42fd5a6e0184c5467e"),
    ):
        assert path.resolve(strict=True) == path and path.lstat().st_nlink == 1
        raw = path.read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        assert b"\r" not in lf and raw in (lf, lf.replace(b"\n", b"\r\n"))
        assert hashlib.sha256(lf).hexdigest() == digest
    spec = importlib.util.spec_from_file_location("w15", launcher)
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    return w


def preflight(w):
    assert not (TASK / "STOP").exists()
    for label, expected in GATES.items():
        try:
            w.blob(BASE / label, expected)
        except Exception:
            print("REFUSED gate", label, file=sys.stderr)
            raise SystemExit(1) from None
    w.blob(PACKETS / "W15-WORKSPACE/a1/integration.json",
           "0d8a1e2c79455a67222d2bd2c5ae3f25d345b647cab6ddc710c23f878c2335ca")
    w.blob(PACKETS / "W11/a1/s9-recipe-baseline.json",
           "7512cd8f5d02cf9d7b7748cbcdf4d8b6fc5fbe397d2a613e1d6ba92e2aa279dd")
    pins = w.preflight()
    pins.update({BASE / label: expected for label, expected in GATES.items()})
    pins.update({path: w.sha(w.blob(path)) for path in (SCRIPT, ADAPTER, Path(w.__file__))})
    return pins


def run_child(w, here, phase, checkpoint):
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE",
                                      "NUMBER_OF_PROCESSORS", "OS")}
    env.update(dict.fromkeys(w.HOME, str(here)))
    env.update(PATH=str(w.PYTHON.parent) + ";" + os.path.join(env["SYSTEMROOT"], "System32"),
               DBOS_DISABLE_TELEMETRY="true", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true",
               HIVE_RESOURCE_FIXTURE="1", PYTHONDONTWRITEBYTECODE="1")
    assert here.resolve(strict=True) == here and w.tree(here) == checkpoint["tree"]
    command = [str(w.PYTHON), "-IB", "-S", str(SCRIPT), phase, "pilot"]
    with subprocess.Popen(command, cwd=here, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            output, err = proc.communicate(json.dumps(checkpoint).encode(), timeout=70)
        except BaseException:
            proc.kill()
            proc.wait()
            raise
    if proc.returncode or err:
        # Never forward raw child text, exception values, paths or screen frames.
        print("FAIL", phase, re.findall(rb'([\w_]+\.py)", line (\d+)', err)[-8:])
        raise SystemExit(1)
    assert len(output) < 16000
    data = json.loads(output)
    assert data["phase"] == phase and data["checkpoint"]["tree"] == w.tree(here)
    print("PASS", phase, json.dumps(data, sort_keys=True), flush=True)
    return data


def launch(group):
    assert Path.cwd() == BASE.resolve() == BASE and TASK.resolve(strict=True) == TASK
    assert not sys.flags.no_site and group in GROUPS
    with tempfile.TemporaryDirectory(dir=TASK, prefix="pins-") as private:
        sys.pycache_prefix = private
        w = approved_launcher()
        pins = preflight(w)
        complete = []
        for sequence in GROUPS[group]:
            with tempfile.TemporaryDirectory(dir=w.PACKET, prefix="desk-") as tmp:
                here = Path(tmp)
                checkpoint = dict(tree=w.tree(here), code=[pins[ADAPTER], pins[SCRIPT]])
                for phase in sequence:
                    data = run_child(w, here, phase, checkpoint)
                    checkpoint = data["checkpoint"]
                    if phase in ("restart", "glass"):
                        complete.append(data["facts"])
                    assert pins == preflight(w)
            assert not here.exists()
        if group == "test":
            a, b = complete
            assert all(a[k] != b[k] for k in ("job", "binding", "verdict", "definition", "result", "archive_sha"))
            assert all(x != y for x, y in zip(a["outputs"], b["outputs"], strict=True))
    assert not Path(private).exists()
    print(json.dumps(dict(group=group, cleanup=True, unchanged=True, pins=len(pins), fixture=True,
                          activation="NOT_RUN", registration="NOT_RUN", live_billing="NOT_RUN",
                          cloud_transport="NOT_RUN", wall_s=round(time.monotonic() - START, 3))))


def child(phase):
    here = Path.cwd()
    assert sys.flags.no_site and phase in {p for group in GROUPS.values() for seq in group for p in seq}
    assert here.parent == PACKETS / "W15-WORKSPACE/a1" and re.fullmatch("desk-[a-z0-9_]{8}", here.name)
    assert here.resolve(strict=True) == here and os.environ["HIVE_RESOURCE_FIXTURE"] == "1"
    sys.pycache_prefix = str(here / "pycache")
    w = approved_launcher()
    assert Path(sys.executable) == w.PYTHON and all(Path(os.environ[k]) == here for k in w.HOME)
    checkpoint = json.loads(sys.stdin.buffer.read(4096))
    assert checkpoint["tree"] == w.tree(here)
    pins = preflight(w)
    assert checkpoint["code"] == [pins[ADAPTER], pins[SCRIPT]]
    loop = asyncio.new_event_loop()  # Only stdlib's own Windows self-pipe precedes isolation.
    transport = Mock()
    sys.addaudithook(lambda event, args: transport(event) if event.startswith("socket.") else None)
    denied = w.isolate(here, pins, set())
    try:
        sys.modules["attr"] = None
        sys.path[:] = [str(Path(sys.base_prefix) / d) for d in ("DLLs", "Lib")] + [str(w.SITE), str(BASE)]
        from scaffold.runner import stage_receipt as stage, test_site_recipe
        gateway = stage._gateway_module()
        from scaffold.workspace import provider_settings as s
        import textual
        assert s.gateway is gateway and Path(s.__file__).resolve() == ADAPTER
        assert Path(s.desk.__file__).resolve() == w.SOURCE and textual.__version__ == "6.2.1"
        assert Path(textual.__file__).resolve() == w.SITE / "textual/__init__.py"
        assert GATES == {rel: digest for _, rel, digest in s.RECORDS} and not s.record_gate()
        if phase != "restart":
            assert not any(here.iterdir())
            (here / "policy.yaml").write_bytes(s.desk.POLICY)
            for name in s.desk.GOALS:
                (here / name).mkdir()
                for file, data in test_site_recipe.site(name).items():
                    (here / name / file).write_bytes(data)
        host = s.desk.Desk(checkpoint.get("ticket"))
        start = time.monotonic()
        run = exercise(phase, w, s, host, denied, transport)
        facts = loop.run_until_complete(asyncio.wait_for(run, timeout=55))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
    finally:
        loop.close()
    transport.assert_not_called()
    assert not denied and not (w.LEDGER / "STOP").exists() and not s.record_gate()
    print(json.dumps(dict(phase=phase, prep_s=round(start - START, 3), run_s=round(time.monotonic() - start, 3),
                          facts=facts, socket_events=transport.call_count,
                          checkpoint=dict(ticket=host.ticket, tree=w.tree(here), code=checkpoint["code"]))))


CANARY = "SYNTHETIC-DISCARD"


async def exercise(phase, w, s, host, denied, transport):
    size = w.FOCUS["wide" if phase in ("hold", "contract") else "narrow"]
    facts = {"size": size, "denials_ms": []}
    launch_at = time.monotonic()
    app = s.ProviderDesk(host)
    async with app.run_test(size=size) as pilot:
        async def see(keys, *expected):
            if keys:
                await pilot.press(*keys.split())
            await pilot.pause()
            rows = [strip.text.rstrip() for strip in app.screen._compositor.render_strips()]
            assert app.is_headless and app.size == size and len(rows) == size[1]
            assert all(len(row) <= size[0] and re.fullmatch(r"[ -~\u2580-\u259f]*", row) for row in rows)
            frame = "\n".join(rows)
            assert all(word not in frame for word in (CANARY, "Traceback", str(BASE), str(host.root), "file:"))
            assert all(word in frame for word in expected)
            if isinstance(app.screen, s.CloudReview):
                assert "CLOUD OFF" in frame and "Nothing sent" in frame and "No job submitted" in frame
                assert "D16 limits paid use to $0" in frame and "prompts and project files" in frame
                assert "terms and retention" in frame and "Esc cancels" in frame
                assert "check a sample site locally" in frame and "No AI" in frame
                assert "Enter to choose" in frame
                assert all(label in frame for label in app.screen.labels.values())
                assert "> " + app.screen.labels[app.focused.id[-1]] in frame
            else:
                assert "Cloud off" in frame and all(label in frame for label in s.desk.LABELS.values())

        async def review(key):
            before = w.tree(host.root)
            await see("s", "Settings", "V   Review unknown cost", "F   Review free claim")
            await see(key, "> Y Check", "Review only", "Advertised free" if key == "f" else "Price unknown")
            started = time.monotonic()
            await see("enter", s.DENIED, "> L Back")
            facts["denials_ms"].append(round(1000 * (time.monotonic() - started)))
            await see("y", s.STALE)
            await see("l", "Cloud off")
            assert before == w.tree(host.root)

        await see("", "On hold" if phase == "restart" else "Choose a sample")
        facts["first_frame_ms"] = round(1000 * (time.monotonic() - launch_at))
        if phase == "security":
            facts.update(security(w, s, host, denied, transport))
            await see("s v", "Review only")
            with patch.object(s, "_decide", side_effect=RuntimeError(CANARY)):
                await see("y", s.FAULT)
            assert not host.state.exists()
            await see("l 1 p d h", "On hold")
            saved = host.ticket.copy()
            await see("s f", "Review only")
            # A genuine out-of-band W15 release invalidates the witness held by this desk.
            s.desk.Desk(saved).act("u")
            await see("y", s.FAULT)
            await see("l", "No trusted result")
            w.refuses(lambda: s.desk.Desk(saved), ValueError, "stale witness")
            facts["stale_job"] = "withheld"
        elif phase == "contract":
            await see("1 p", "woodcut portfolio", "D to queue")
            await review("v")
            assert not host.ticket and host.name == "prints" and host.planned and not host.state.exists()
            await see("d a h", "On hold")
            saved, tree = host.ticket.copy(), w.tree(host.root)
            await see("s f tab", "> X Disable")
            await see("enter", "Disabled. Review cleared")
            await see("y", s.STALE)
            await see("l", "On hold")
            await see("s v c", "Review cancelled")
            await see("l", "On hold")
            assert host.ticket == saved and w.tree(host.root) == tree
            tile = host.root / "prints/grain.svg"
            original = tile.read_bytes()
            changed = original.replace(b"tan", b"red")
            assert len(changed) == len(original) and changed != original
            await see("s v", "Review only")
            tile.write_bytes(changed)
            await see("y", s.FAULT)
            await see("l", "No trusted result")
            await see("u", "No trusted result")
            w.refuses(host.archive)
            job = s.desk.work_orders.inspect(host.state, saved["job"])
            assert job["desired_state"] == "PAUSED" and job["cursor"] == 1
            facts.update(changed_input="withheld", cancel="held", disable="held", withdrawn="refused")
        else:
            if phase == "restart":
                before = w.tree(host.root)
                await see("s y", "Unknown key", "On hold")
                assert before == w.tree(host.root)
                await review("f")
                await see("z", "On hold")
                assert before == w.tree(host.root)
                await see("u", "Links checked", "1 of 2")
            else:
                await review("v" if phase == "hold" else "f")
                assert not host.name and not host.ticket and not host.state.exists()
                await see("tab enter" if phase == "glass" else "1",
                          "glass gallery" if phase == "glass" else "woodcut portfolio")
                await see("p", "20 active seconds")
                await see("d d", "Queued")
                await see("a a", "Links checked")
                if phase == "hold":
                    await see("h", "On hold")
                    await review("f")
                    before = w.tree(host.root)
                    await see("s g b", "Greek", "High", "On hold")
                    await see("v escape", "Review cancelled")
                    await see("l", "On hold")
                    await review("v")
                    await see("s f", "Review only")
                    interrupted = app.screen.review
                    await pilot.press("q")
            if phase != "hold":
                await see("z", "Verified", "preview.zip")
                archive, proof = host.archive()
                before = w.tree(host.root)
                await see("o", proof[:32], proof[32:], "5 files")
                await see("t", "0 model calls", "$0 spend")
                await see("z", "Verified")
                assert host.archive() == (archive, proof) and w.tree(host.root) == before
                facts.update(archive_sha=w.sha(archive), archive_bytes=len(archive))
            job, view = host.inspect()
            facts.update(w.report(s.desk, job, view))
            assert facts["attempts"] == ([1] if phase == "hold" else [1, 1])
        if phase != "hold":
            await pilot.press("q")
    assert not app.is_running
    if phase == "hold":
        assert not interrupted.pending and before == w.tree(host.root)
        facts["interruption"] = "cleared"
    return facts


def security(w, s, host, denied, transport):
    before = w.tree(host.root)
    offer = s.Offer.UNKNOWN
    with patch.object(s, "_decide", wraps=s._decide) as decide:
        bad = [dict(offer=offer, **{field: CANARY}) for field in (
            "provider", "endpoint", "price", "scope", "terms", "budget", "consent", "persona")]
        bad += [dict(price=0, consent=True), dict(price=1, consent=True), s.Review(offer), None]
        for request in bad:
            session = s.ReviewSession(host, offer)
            assert session.check(request) == s.STALE and session.pending is None
        assert not s.ReviewSession(host, CANARY).pending
        expired = s.ReviewSession(host, offer)
        expired.deadline = time.monotonic() - 1
        assert expired.check(expired.pending) == s.STALE
        session = s.ReviewSession(host, offer)
        withdrawn = session.pending
        session.withdraw()
        assert session.check(withdrawn) == s.STALE
        for i, (label, path, _) in enumerate(s.RECORDS):
            session = s.ReviewSession(host, offer)
            changed = list(s.RECORDS)
            changed[i] = (label, path, "0" * 64)
            with patch.object(s, "RECORDS", tuple(changed)):
                assert not s.ReviewSession(host, offer).pending
                assert label in session.check(session.pending)
        decide.assert_not_called()
        session = s.ReviewSession(host, s.Offer.FREE)
        original = session.pending
        assert session.check(original) == s.DENIED and session.check(original) == s.STALE
        decide.assert_called_once()
        _, query = decide.call_args.args
    assert query.kind is s.gateway.DecisionKind.MODEL_ROUTE
    assert query.payload == dict(task_id="w18-local-review", candidates=[s.ROUTE], requested_tokens=0)
    real = s._decide(host, query)
    assert real.outcome == "BLOCKED" and real.inputs_sha256 == query.sha256()
    # The disposable policy describes a fictitious candidate with no provider or endpoint.
    # The at-cap decision is a policy control only. Never dispatch or touch the W15 policy.
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory(dir=host.root, prefix="policy-") as raw:
        folder = Path(raw)
        candidate = "fixture-token-limit"
        (folder / "policy.yaml").write_text(json.dumps({
            "policy_version": 1,
            "context": {"hard_dispatch_ratio": 0.8},
            "models": {candidate: {"context_window_tokens": 100, "default_available": True}}
        }), encoding="utf8")
        trial = SimpleNamespace(root=folder, state=folder / "state")
        before_trial = w.tree(folder)
        for tokens in (80, 81):
            request = s.gateway.DecisionRequest(s.gateway.DecisionKind.MODEL_ROUTE, dict(
                task_id="w18-limit-probe", candidates=[candidate], requested_tokens=tokens))
            decision = s._decide(trial, request)
            assert decision.inputs_sha256 == request.sha256() and decision.kind is request.kind
            if tokens == 80:
                assert decision.outcome == candidate and decision.evidence == (candidate,)
            else:
                assert decision.outcome == "BLOCKED" and decision.evidence == ()
                assert decision.reasons == (candidate + ": context utilization 81.00% exceeds hard dispatch ratio 80%",)
            assert w.tree(folder) == before_trial and not trial.state.exists() and not denied
            transport.assert_not_called()
    assert not folder.exists()
    corrupt = [replace(real, **change) for change in (
        dict(outcome="ALLOW"), dict(kind=s.gateway.DecisionKind.PERMISSION_CHECK), dict(inputs_sha256="0" * 64),
        dict(policy_version=True), dict(policy_version=2), dict(reasons=(CANARY,)), dict(evidence=(CANARY,)))]
    for answer in [*corrupt, None, {"outcome": "BLOCKED"}]:
        session = s.ReviewSession(host, offer)
        with patch.object(s, "_decide", return_value=answer):
            assert session.check(session.pending) == s.FAULT and not session.pending
    assert before == w.tree(host.root) and not host.state.exists() and not denied
    transport.assert_not_called()
    # Exercise the audit tripwire with synthetic events only. Do not construct a socket.
    for event in ("socket.connect", "subprocess.Popen"):
        w.refuses(lambda: sys.audit(event), PermissionError)
    assert denied == ["socket.connect", "subprocess.Popen"]
    transport.assert_called_once_with("socket.connect")
    denied.clear()
    transport.reset_mock()
    return dict(invalid_reviews=len(bad), invalid_decisions=len(corrupt) + 2, changed_gates=len(s.RECORDS),
                dwell_expired=True, replay="refused", model_route=real.outcome, decision_sha=real.sha256(),
                input_sha=query.sha256(), synthetic_audit_denials=2,
                at_limit_tokens=80, over_limit_tokens=81, over_limit=decision.outcome,
                over_limit_reasons=decision.reasons)


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 11):
        raise SystemExit(1)
    assert Path(__file__).resolve() == SCRIPT
    if len(sys.argv) == 3 and sys.argv[2] == "pilot":
        child(sys.argv[1])
    else:
        try:
            assert len(sys.argv) == 2
            launch(sys.argv[1])
        except (Exception, KeyboardInterrupt):
            print("FAIL   /   Check local pins, isolation and limits.")
            raise SystemExit(1) from None
