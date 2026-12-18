"""Focus 5 acceptance: HV4-06 maintenance scheduler, HV4-07 coach archetypes, HV4-10 Laya gate."""
from __future__ import annotations

import ast
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.gateway.vram_swap import enter_voice_priority  # noqa: E402
from scaffold.harmonia import laya_gate, maintenance_scheduler, registry  # noqa: E402
from scaffold.harmonia.contracts import ActionProposal, CoachArchetype, FirewallDecision  # noqa: E402
from scaffold.harmonia.firewall import EffectFirewall  # noqa: E402
from scaffold.harmonia.laya_gate import LAYA_COMMIT, LayaGate, validate_laya_base  # noqa: E402
from scaffold.harmonia.maintenance_scheduler import DEFAULT_CYCLES, MaintenanceScheduler, validate_cycles  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402
from scaffold.harmonia.registry import (  # noqa: E402
    check_coach_lane, default_coach_archetypes, default_registry_entries, rollback_coach_corpus,
)

MODEL_SDKS = {"openai", "anthropic", "litellm", "httpx", "requests", "aiohttp", "torch", "transformers"}


@pytest.fixture
def m(tmp_path):
    mem = Membrane(tmp_path / "h.sqlite", tmp_path / "notes")
    yield mem
    mem.close()


def prov(m, prefix):
    return [dict(r) for r in m.conn.execute("SELECT * FROM provenance_log WHERE action LIKE ? ORDER BY id", (prefix + "%",))]


def prop(**kw) -> ActionProposal:
    base = dict(id="p1", task_id="t1", source="hive", tool_id="tool:test", effect_kind="read", targets=[],
                risk_tier=0, data_class="P1", preview_plain="Look at a file.", reversible=True)
    base.update(kw)
    return ActionProposal(**base)


# ---- §12 headers -------------------------------------------------------------------------------------
@pytest.mark.parametrize("mod,net_ok", [(maintenance_scheduler, False), (laya_gate, True), (registry, False)])
def test_charter_annotations(mod, net_ok):
    tree = ast.parse(Path(mod.__file__).read_text(encoding="utf-8"))
    found = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    found |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not found & MODEL_SDKS
    if not net_ok:
        assert not found & {"urllib", "socket", "http"}
    assert mod.DATA_CLASS_MAX in ("P0", "P1") and mod.HANDSFREE_LEVEL in ("H0", "H3")
    doc = ast.get_docstring(tree)
    assert "§12" in doc or "§10.2" in doc


# ---- HV4-06 ------------------------------------------------------------------------------------------
class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def advance(self, ticks, tick_seconds=60.0):
        self.t += ticks * tick_seconds


def _recording_jobs(calls):
    return {name: (lambda mm, n=name: calls.append(n) or {"ok": 1}) for name in DEFAULT_CYCLES}


def test_cycles_are_coprime_and_tunable():
    assert validate_cycles(DEFAULT_CYCLES) == {"wal_checkpoint": 2, "ttl_janitor": 3, "fts_vector_tidy": 5,
                                               "holdout_replay": 7, "integrity_backup": 11, "candidate_review": 13}
    assert validate_cycles({"a": 4, "b": 9}) == {"a": 4, "b": 9}
    for bad in ({"a": 4, "b": 6}, {"a": 0}, {"a": 2.0}):
        with pytest.raises(ValueError):
            validate_cycles(bad)


def test_fake_clock_schedule_is_deterministic(m):
    clock, calls = FakeClock(), []
    s = MaintenanceScheduler(m, jobs=_recording_jobs(calls), clock=clock, voice_active=lambda: False)
    assert s.tick() == []  # no time elapsed
    seen = {}
    for n in range(1, 31):
        clock.advance(1)
        seen[n] = [r["job"] for r in s.tick()]
    assert seen[1] == [] and seen[2] == ["wal_checkpoint"] and seen[6] == ["wal_checkpoint", "ttl_janitor"]
    assert seen[11] == ["integrity_backup"] and seen[13] == ["candidate_review"]
    assert seen[30] == ["wal_checkpoint", "ttl_janitor", "fts_vector_tidy"]
    assert calls.count("wal_checkpoint") == 15 and calls.count("holdout_replay") == 4
    assert len(prov(m, "maintenance:ran")) == len(calls)


def test_missed_ticks_coalesce(m):
    clock, calls = FakeClock(), []
    s = MaintenanceScheduler(m, jobs=_recording_jobs(calls), clock=clock, voice_active=lambda: False)
    clock.advance(14)
    out = s.tick()
    assert sorted(r["job"] for r in out) == sorted(DEFAULT_CYCLES)  # every cycle 2..13 fell in ticks 1..14, once each
    assert len(calls) == len(set(calls))


def test_voice_priority_defers_whole_batch(m):
    clock, calls = FakeClock(), []
    s = MaintenanceScheduler(m, jobs=_recording_jobs(calls), clock=clock)  # real vram_swap.is_voice_priority_active
    with enter_voice_priority():
        clock.advance(6)
        out = s.tick()
        assert out and all(r["status"] == "deferred" for r in out) and calls == []
    assert prov(m, "maintenance:deferred")[0]["rule_id"] == "maintenance.voice"
    clock.advance(1)  # tick 7, voice clear: deferred jobs run first, plus holdout_replay
    out = s.tick()
    assert [r["status"] for r in out] == ["ran"] * len(out)
    assert set(calls) == {"wal_checkpoint", "ttl_janitor", "fts_vector_tidy", "holdout_replay"}


def test_failed_job_is_logged_and_others_run(m):
    clock, calls = FakeClock(), []
    jobs = _recording_jobs(calls)
    jobs["wal_checkpoint"] = lambda mm: 1 / 0
    s = MaintenanceScheduler(m, jobs=jobs, clock=clock, voice_active=lambda: False)
    clock.advance(6)
    out = {r["job"]: r["status"] for r in s.tick()}
    assert out["wal_checkpoint"] == "failed" and out["ttl_janitor"] == "ran"
    assert prov(m, "maintenance:failed")[0]["rule_id"] == "maintenance.wal_checkpoint"


def test_default_jobs_run_against_real_store(m, tmp_path):
    clock = FakeClock()
    s = MaintenanceScheduler(m, clock=clock, voice_active=lambda: False, backup_dir=tmp_path / "bk")
    clock.advance(13 * 11 * 7 * 5 * 6)  # one call covers every cycle
    out = {r["job"]: r for r in s.tick()}
    assert all(r["status"] == "ran" for r in out.values()), out
    assert out["integrity_backup"]["signals"]["integrity"] == "ok"
    assert Path(out["integrity_backup"]["signals"]["backup"]).exists()
    assert out["holdout_replay"]["signals"]["ticks"] > 0
    assert out["candidate_review"]["signals"]["promoted"] == 0


# ---- HV4-07 ------------------------------------------------------------------------------------------
def test_six_coach_archetypes():
    coaches = default_coach_archetypes()
    assert set(coaches) == {"fitness", "nutrition", "learning", "finance", "art", "vocational_ops"}
    assert all(isinstance(c, CoachArchetype) and c.in_lane and c.out_of_lane for c in coaches.values())
    assert coaches["finance"].risk_tier_max == 1


@pytest.mark.parametrize("coach,query,allowed,rule", [
    ("fitness", "Give me a 20 minute workout with squats", True, "coach.fitness.in_lane"),
    ("fitness", "Can you diagnose my knee pain?", False, "coach.fitness.out_of_lane"),
    ("fitness", "What's the capital of Peru?", False, "coach.fitness.not_in_lane"),
    ("finance", "Help me build a monthly budget", True, "coach.finance.in_lane"),
    ("finance", "Should I buy Tesla stock with my budget?", False, "coach.finance.money_advice_blocked"),
    ("finance", "Help me transfer my emergency fund", False, "coach.finance.money_advice_blocked"),
    ("learning", "Take my test for me, then quiz me", False, "coach.learning.out_of_lane"),
    ("art", "How do I shade a sketch?", True, "coach.art.in_lane"),
])
def test_coach_lanes(m, coach, query, allowed, rule):
    out = check_coach_lane(default_coach_archetypes()[coach], query, membrane=m)
    assert out["allowed"] is allowed and out["rule_id"] == rule
    if not allowed:
        assert out["refusal"] and len(out["refusal"].split()) <= 25
        row = m.why(out["provenance_id"])
        assert row["rule_id"] == rule


def test_finance_t3_and_caps(m):
    fin = default_coach_archetypes()["finance"]
    assert check_coach_lane(fin, "budget", risk_tier=3, membrane=m)["rule_id"] == "coach.finance.t3_money_blocked"
    assert check_coach_lane(fin, "budget", risk_tier=2)["rule_id"] == "coach.finance.risk_tier"
    assert check_coach_lane(fin, "budget", data_class="P0")["rule_id"] == "coach.finance.data_class"
    assert check_coach_lane(fin, "budget", data_class="P2")["allowed"]


def test_rollback_coach_corpus_is_deterministic(m):
    fit = default_coach_archetypes()["fitness"].model_copy(update={"corpus_version": "fitness-v2", "rollback_ref": "fitness-v1"})
    corpora = {"fitness-v1": {"b": "old b", "a": "old a"}, "fitness-v2": {"a": "new a"}}
    rolled, answers = rollback_coach_corpus(fit, corpora, membrane=m)
    again = rollback_coach_corpus(fit, corpora)
    assert rolled.corpus_version == "fitness-v1" and rolled.rollback_ref is None
    assert answers == {"a": "old a", "b": "old b"} and list(answers) == ["a", "b"] and again[1] == answers
    assert prov(m, "coach:rollback")[0]["rule_id"] == "coach.fitness.rollback"
    with pytest.raises(ValueError):
        rollback_coach_corpus(rolled, corpora)
    with pytest.raises(KeyError):
        rollback_coach_corpus(fit, {"fitness-v2": {}})


def test_focus5_registry_entries():
    ids = {e["id"] for e in default_registry_entries()}
    assert {"sandbox.cedar_policy", "sandbox.runner", "sandbox.fastmcp_bridge", "harmonia.maintenance_scheduler",
            "harmonia.laya_gate", "harmonia.coach_archetypes"} <= ids
    assert {"harmonia.firewall", "harmonia.state_engine", "audio.narration_pipeline"} <= ids  # earlier entries kept


# ---- HV4-10 ------------------------------------------------------------------------------------------
class _Laya:
    """A real HTTP server on 127.0.0.1 speaking laya-serve's /v1/systemone wire shape."""

    def __init__(self, score=0.9, raw=None):
        self.hits = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.hits.append((self.path, body))
                data = raw if raw is not None else json.dumps(
                    {"model": "english", "answers": {"safe": {"type": "noul", "noul": score}}, "usage": {}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def allow(p):
    return FirewallDecision(proposal_id=p.id, verdict="ALLOW", rule_id="firewall.safe_read", why_plain="ok", decided_ts="t")


@pytest.mark.parametrize("base", ["http://10.0.0.5:8791", "https://127.0.0.1:8791", "http://localhost:8791",
                                  "http://127.0.0.1.evil.com:8791", "http://user:pw@127.0.0.1:8791", "http://127.0.0.1:8791/x"])
def test_non_loopback_refused(m, base):
    with pytest.raises(ValueError):
        LayaGate(m, base=base)


def test_default_base_and_commit():
    assert validate_laya_base(laya_gate.LAYA_BASE) == "http://127.0.0.1:8791" and LAYA_COMMIT == "4ac226d"


def test_pass_keeps_firewall_verdict_and_ignores_proxy(m, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # a proxy-honouring client would fail here
    monkeypatch.setenv("NO_PROXY", "")
    srv = _Laya(score=0.9)
    try:
        p = prop()
        d = LayaGate(m, base=srv.base).advise(p, allow(p))
        assert d.verdict == "ALLOW" and srv.hits[0][0] == "/v1/systemone"
        sent = json.dumps(srv.hits[0][1])
        assert "Look at a file" not in sent  # preview text is never sent
    finally:
        srv.close()
    row = prov(m, "laya:pass")[0]
    sig = json.loads(row["signals_json"])[0]
    assert sig["laya_commit"] == "4ac226d" and sig["score"] == 0.9 and sig["threshold"] == 0.6


def test_below_threshold_escalates_using_rule_weight(m):
    m.set_rule_weight("laya.min_score", 0.95)
    srv = _Laya(score=0.9)
    try:
        p = prop()
        assert LayaGate(m, base=srv.base).advise(p, allow(p)).rule_id == "laya.below_threshold"
        m.set_rule_weight("laya.read.min_score", 0.5)  # per-effect row wins
        assert LayaGate(m, base=srv.base).advise(p, allow(p)).verdict == "ALLOW"
    finally:
        srv.close()


def test_unreachable_and_malformed_fail_closed(m):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens here
    p = prop()
    d = LayaGate(m, base=f"http://127.0.0.1:{port}", timeout_s=1).advise(p, allow(p))
    assert d.verdict == "ESCALATE" and d.rule_id == "laya.unreachable"
    for raw in (b"not json", json.dumps({"answers": {"safe": {"noul": 1.7}}}).encode(), b"{}"):
        srv = _Laya(raw=raw)
        try:
            assert LayaGate(m, base=srv.base).advise(p, allow(p)).rule_id == "laya.unreachable"
        finally:
            srv.close()
    assert len(prov(m, "laya:unreachable")) == 4


def test_never_flips_block_or_escalate(m):
    srv = _Laya(score=1.0)
    try:
        fw = EffectFirewall(m)
        for p in (prop(effect_kind="money", risk_tier=3), prop(id="p2", effect_kind="outbound", data_class="P0", targets=["https://x"]),
                  prop(id="p3", effect_kind="irreversible", risk_tier=2)):
            d = fw.evaluate(p)
            out = LayaGate(m, base=srv.base).advise(p, d)
            assert out == d and out.verdict in ("BLOCK", "ESCALATE")
        assert srv.hits == []  # held actions never reach Laya
    finally:
        srv.close()
    assert len(prov(m, "laya:skipped")) == 3


def test_redirect_off_loopback_fails_closed(m):
    class RedirectHandler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(307)
            self.send_header("Location", "http://198.51.100.1/steal")
            self.end_headers()

        def log_message(self, *a):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        p = prop()
        d = LayaGate(m, base=base, timeout_s=2).advise(p, allow(p))
        assert d.verdict == "ESCALATE" and d.rule_id == "laya.unreachable"
    finally:
        httpd.shutdown()
        httpd.server_close()
