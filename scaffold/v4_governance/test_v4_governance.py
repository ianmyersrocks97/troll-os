"""Live tests for the v4 governance delta. No network, no fixture allowlists, no paid spend.

Charter §12 module header values below.
"""
from __future__ import annotations

import hashlib
import importlib
import multiprocessing
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from . import _ledger_worker, doctor_inventory, episodes_and_reports as er
from . import sqlite_ledger as sl
from . import trust_ladder as tl
from . import vram_broker as vb

pkg_init = importlib.import_module(__package__)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"


# =============================== ledger ===============================================
def test_50_spawn_processes_one_chain_zero_forks(tmp_path, capsys):
    db = tmp_path / "ledger.db"
    sl.SqliteUsageLedger(db)  # create schema/WAL once, workers only contend on writes
    n_proc, rounds = 50, 3
    per_worker_timeout_s = 60.0
    ctx = multiprocessing.get_context("spawn")
    gate, results = ctx.Event(), ctx.Queue()
    procs = [ctx.Process(target=_ledger_worker.worker_main, args=(str(db), i, rounds, gate, results))
             for i in range(n_proc)]
    t0 = time.perf_counter()
    got = []
    try:
        for p in procs:
            p.start()
        gate.set()
        last_progress = time.perf_counter()
        while len(got) < n_proc:
            try:
                got.append(results.get(timeout=1.0))
                last_progress = time.perf_counter()
            except queue.Empty:
                dead_err = [p for p in procs if not p.is_alive() and p.exitcode not in (0, None)]
                if dead_err:
                    pytest.fail(
                        f"spawn worker(s) died prematurely: "
                        f"{[(p.pid, p.exitcode) for p in dead_err]}"
                    )
                if all(not p.is_alive() for p in procs) and len(got) < n_proc:
                    pytest.fail(f"all workers exited with only {len(got)}/{n_proc} results")
                if time.perf_counter() - last_progress > per_worker_timeout_s:
                    pytest.fail(
                        f"per-worker timeout ({per_worker_timeout_s}s) exceeded with "
                        f"{len(got)}/{n_proc} results"
                    )
        for p in procs:
            p.join(timeout=per_worker_timeout_s)
            if p.is_alive():
                pytest.fail(f"worker pid={p.pid} failed to exit within {per_worker_timeout_s}s")
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
                p.join(timeout=5)
    elapsed = time.perf_counter() - t0
    with capsys.disabled():
        print(f"\n[spawn50] {n_proc} spawn processes, {sum(c for _, c, _ in got)} writes, {elapsed:.1f}s")
    assert [e for _, _, e in got if e] == []
    assert all(p.exitcode == 0 for p in procs)
    ledger = sl.SqliteUsageLedger(db)
    report = ledger.chain_report()
    assert report["forks"] == 0 and report["problems"] == []
    assert ledger.verify_chain() is True
    assert report["length"] == n_proc * rounds * 2 == sum(c for _, c, _ in got)  # every write committed
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM reservations WHERE state='settled'").fetchone()[0] == n_proc * rounds
    assert conn.execute("SELECT COUNT(DISTINCT prev_hash) FROM ledger").fetchone()[0] == report["length"]
    conn.close()


def test_reservation_lifecycle_and_idempotency(tmp_path):
    now = [1000.0]
    led = sl.SqliteUsageLedger(tmp_path / "l.db", clock=lambda: now[0], budget_usd=1.0)
    a = led.reserve("k1", 0.40, "call", ttl_s=60)
    again = led.reserve("k1", 0.40, "call", ttl_s=60)
    assert a == again and a["state"] == "reserved"
    assert led.chain_report()["length"] == 1  # replay wrote nothing
    assert led.settle("k1", 0.25)["state"] == "settled"
    assert led.settle("k1", 0.25)["state"] == "settled"  # idempotent replay
    assert led.spend_micro() == 250_000
    with pytest.raises(sl.ReservationStateError):
        led.release("k1")  # settled is terminal
    led.reserve("k2", 0.30)
    assert led.release("k2")["state"] == "released"
    assert led.release("k2")["state"] == "released"
    led.reserve("k3", 0.20, ttl_s=10)
    with pytest.raises(sl.BudgetExceededError):
        led.reserve("k4", 0.60)  # 0.25 settled + 0.20 held + 0.60 > 1.00
    with pytest.raises(sl.BudgetExceededError):
        led.settle("k3", 0.90)  # actual above reserved max
    now[0] += 11
    assert led.expire_reservations() == ["k3"]
    assert led.get_reservation("k3")["state"] == "expired"
    assert led.spend_micro() == 250_000  # expired hold is freed
    # late-arriving settlement on an expired reservation is accepted so spend is never lost
    assert led.settle("k3", 0.1)["state"] == "settled"
    assert led.spend_micro() == 350_000
    with pytest.raises(sl.ReservationStateError):
        led.settle("k2", 0.1)  # released is still terminal
    assert led.verify_chain()


def test_ledger_spend_integrity_negative_settle_expired_replay_and_sync_full(tmp_path):
    now = [2000.0]
    db = tmp_path / "integrity.db"
    led = sl.SqliteUsageLedger(db, clock=lambda: now[0], budget_usd=1.0)
    conn = led._connect()
    try:
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 2  # FULL
    finally:
        conn.close()

    with pytest.raises(ValueError):
        led.reserve("neg-res", -0.05)
    led.reserve("k-neg", 0.50, ttl_s=10)
    with pytest.raises(ValueError):
        led.settle("k-neg", -0.01)
    with pytest.raises(ValueError):
        led.settle("k-neg", float("nan"))
    # SQLite CHECK(settled_micro >= 0) also guards storage directly
    with sqlite3.connect(db) as raw:
        with pytest.raises(sqlite3.IntegrityError):
            raw.execute("UPDATE reservations SET settled_micro=-1 WHERE idempotency_key='k-neg'")

    # Replaying reserve() on an overdue reservation (even before expire_reservations) is refused
    now[0] += 15
    with pytest.raises(sl.ReservationStateError):
        led.reserve("k-neg", 0.50, ttl_s=10)

    # After explicit expiry, reserve() replay is refused, release() is refused, late settle() succeeds
    assert led.expire_reservations() == ["k-neg"]
    with pytest.raises(sl.ReservationStateError):
        led.reserve("k-neg", 0.50, ttl_s=10)
    with pytest.raises(sl.ReservationStateError):
        led.release("k-neg")
    settled = led.settle("k-neg", 0.12)
    assert settled["state"] == "settled" and settled["settled_micro"] == 120_000
    assert led.spend_micro() == 120_000
    assert led.verify_chain()


def test_shared_mount_guard_blocks_unc_remote_and_mnt_across_all_stores(tmp_path, monkeypatch):
    host = tl.generate_host_key(tmp_path / "k" / "host.pem")
    user = tl.generate_host_key(tmp_path / "k" / "user.pem")
    bad_paths = [
        r"\\fileserver\share\state.db",
        r"\\?\UNC\fileserver\share\state.db",
        r"\\wsl$\Ubuntu\home\x\state.db",
        "//fileserver/share/state.db",
        "/mnt/c/state.db",
        Path("/mnt/c/state.db"),
    ]
    for bad in bad_paths:
        assert sl.is_container_mounted_path(bad) is True
        with pytest.raises(sl.LedgerUnavailableError):
            sl.SqliteUsageLedger(bad)
        with pytest.raises(sl.LedgerUnavailableError):
            tl.TrustRegistry(bad, host.verifier, user.verifier)
        with pytest.raises(sl.LedgerUnavailableError):
            er.EpisodeLogger(bad, user)

    # Simulated Windows DRIVE_REMOTE (GetDriveTypeW == 4) on Z:\
    monkeypatch.setattr(
        sl,
        "_get_drive_type",
        lambda root: sl.DRIVE_REMOTE if root.upper().startswith("Z:") else 3,
    )
    remote = r"Z:\mapped_share\state.db"
    assert sl.is_container_mounted_path(remote) is True
    with pytest.raises(sl.LedgerUnavailableError):
        sl.SqliteUsageLedger(remote)
    with pytest.raises(sl.LedgerUnavailableError):
        tl.TrustRegistry(remote, host.verifier, user.verifier)
    with pytest.raises(sl.LedgerUnavailableError):
        er.EpisodeLogger(remote, user)


def test_fail_closed_when_locked_or_unreadable(tmp_path):
    db = tmp_path / "l.db"
    led = sl.SqliteUsageLedger(db, busy_timeout_ms=200)
    led.reserve("ok", 0.01)
    blocker = sqlite3.connect(db, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")  # a real writer lock held in another connection
    try:
        with pytest.raises(sl.LedgerUnavailableError):
            led.reserve("blocked", 0.01)
        with pytest.raises(sl.LedgerUnavailableError):
            led.settle("ok", 0.01)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert led.get_reservation("blocked") is None  # refusal wrote nothing
    assert led.reserve("after", 0.01)["state"] == "reserved"
    bad = tmp_path / "garbage.db"
    bad.write_bytes(b"this is not sqlite" * 400)
    with pytest.raises(sl.LedgerUnavailableError):
        sl.SqliteUsageLedger(bad)
    with pytest.raises(sl.LedgerUnavailableError):
        sl.SqliteUsageLedger(r"\\wsl$\Ubuntu\home\x\ledger.db")
    with pytest.raises(sl.LedgerUnavailableError):
        sl.SqliteUsageLedger("/mnt/c/ledger.db")


def test_chain_structure_blocks_forks_and_detects_tamper(tmp_path):
    db = tmp_path / "l.db"
    led = sl.SqliteUsageLedger(db)
    for i in range(5):
        led.append("note", {"i": i})
    rows = led.entries()
    conn = sqlite3.connect(db)
    with pytest.raises(sqlite3.IntegrityError):  # UNIQUE(prev_hash): a fork cannot be stored
        conn.execute("INSERT INTO ledger(seq, prev_hash, entry_hash, kind, payload, ts_utc) "
                     "VALUES (99, ?, 'x', 'fork', '{}', 1)", (rows[0]["prev_hash"],))
    assert led.verify_chain()
    conn.execute("UPDATE ledger SET payload='{\"i\":999}' WHERE seq=3")
    conn.commit()
    conn.close()
    rep = led.chain_report()
    assert not led.verify_chain() and any("seq 3" in p for p in rep["problems"])


def test_utc_leases_survive_sleep_resume_clock_jump(tmp_path):
    now = [1_700_000_000.0]
    led = sl.SqliteUsageLedger(tmp_path / "l.db", clock=lambda: now[0])
    lease = led.acquire_lease("gpu", "A", ttl_s=30)
    assert lease["generation"] == 1
    assert led.acquire_lease("gpu", "B", ttl_s=30) is None  # live lease blocks others
    now[0] += 20
    assert led.heartbeat_lease("gpu", "A", ttl_s=30)
    now[0] -= 15  # clock stepped backwards must not shorten a live lease
    assert led.heartbeat_lease("gpu", "A", ttl_s=30)
    assert led.get_lease("gpu")["expires_utc"] >= 1_700_000_050.0
    now[0] += 8 * 3600  # laptop sleeps 8 h; UTC wall clock keeps counting
    assert led.heartbeat_lease("gpu", "A") is False  # expired: owner must re-acquire
    assert led.reap_expired_leases() == ["gpu"]
    assert led.get_lease("gpu") is None
    new = led.acquire_lease("gpu", "B", ttl_s=30)
    assert new["owner"] == "B"
    now[0] += 3600
    taken = led.acquire_lease("gpu", "C", ttl_s=30)  # takeover without reap bumps generation
    assert taken["owner"] == "C" and taken["generation"] == new["generation"] + 1
    assert led.heartbeat_lease("gpu", "B") is False


# =============================== trust ================================================
@pytest.fixture()
def keys(tmp_path):
    host = tl.generate_host_key(tmp_path / "hostkeys" / "host.pem")
    user = tl.generate_host_key(tmp_path / "hostkeys" / "user.pem")
    reg = tl.TrustRegistry(tmp_path / "trust.db", host.verifier, user.verifier)
    return host, user, reg


def _rv(host, op, ts, store="*", cap="*", dig="*", adm="*"):
    return host.sign_write({"op": op, "store_scope": store, "capability_id": cap,
                            "artifact_digest": dig, "admission_id": adm, "reason": "t"}, ts=ts)


def test_signed_store_write_rejects_unsigned_tampered_and_wrong_key(keys):
    host, user, reg = keys
    good = _rv(host, "revoke", 1.0, cap="cap.x")
    assert tl.verify_store_write(good, host.verifier)["op"] == "revoke"
    unsigned = {k: v for k, v in good.items() if k != "sig"}
    with pytest.raises(tl.UnsignedWriteError):
        reg.apply_signed(unsigned)
    tampered = {**good, "payload": {**good["payload"], "capability_id": "cap.other"}}
    with pytest.raises(tl.BadSignatureError):
        reg.apply_signed(tampered)
    with pytest.raises(tl.BadSignatureError):
        reg.apply_signed(_rv(user, "revoke", 2.0, cap="cap.x"))  # signed by the wrong key
    with pytest.raises(tl.StoreWriteRejected):
        reg.apply_signed("not a dict")
    with pytest.raises(tl.BadSignatureError):  # a user-grant signature is not a store write
        reg.apply_signed(host.sign_grant({"op": "revoke", "capability_id": "cap.x"}, ts=3.0))
    assert reg.is_revoked("A", "cap.x") is False  # nothing above was applied


def test_host_key_refused_inside_worker_or_temp_roots(tmp_path):
    worker = tmp_path / "worker"
    worker.mkdir()
    with pytest.raises(tl.KeyPathRefused):
        tl.generate_host_key(worker / "sub" / "host.pem", forbidden_roots=[worker])
    external = tmp_path / "external" / "host.pem"
    signer = tl.generate_host_key(external, forbidden_roots=[worker])
    # a copy that ended up in the worker root must be refused on load
    copy = worker / "host.pem"
    copy.write_bytes(external.read_bytes())
    with pytest.raises(tl.KeyPathRefused):
        tl.load_host_key(copy, forbidden_roots=[worker])
    loaded = tl.load_host_key(external, forbidden_roots=[worker])
    assert loaded.verifier.public_bytes == signer.verifier.public_bytes


def test_revocation_store_a_only_then_store_b_only(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, store="A", cap="cap.x"))
    assert reg.is_revoked("A", "cap.x") and not reg.is_revoked("B", "cap.x")
    reg.apply_signed(_rv(host, "revoke", 2.0, store="B", cap="cap.y"))
    assert reg.is_revoked("B", "cap.y") and not reg.is_revoked("A", "cap.y")
    assert not reg.is_revoked("A", "cap.other")


def test_revocation_global_hits_every_store(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, store="*", cap="cap.g"))
    assert reg.is_revoked("A", "cap.g") and reg.is_revoked("B", "cap.g") and reg.is_revoked("Z", "cap.g")
    # store-specific unrevoke cannot shadow an active global revocation (fail closed)
    reg.apply_signed(_rv(host, "unrevoke", 2.0, store="B", cap="cap.g"))
    assert reg.is_revoked("A", "cap.g") and reg.is_revoked("B", "cap.g")
    # lifting the global tombstone clears global revocation, while a store-A revoke still holds for A
    reg.apply_signed(_rv(host, "revoke", 2.5, store="A", cap="cap.g"))
    reg.apply_signed(_rv(host, "unrevoke", 3.0, store="*", cap="cap.g"))
    assert reg.is_revoked("A", "cap.g") and not reg.is_revoked("B", "cap.g")


def test_readmit_after_revoke_with_new_admission_and_signed_unrevoke(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, store="A", cap="cap.x", adm="adm-1"))
    assert reg.is_revoked("A", "cap.x", admission_id="adm-1")
    # re-admit: a fresh admission of the same capability is not caught by the old tombstone
    assert not reg.is_revoked("A", "cap.x", admission_id="adm-2")
    # signed un-revoke of the original row
    out = reg.apply_signed(_rv(host, "unrevoke", 2.0, store="A", cap="cap.x", adm="adm-1"))
    assert out["state"] == "unrevoked" and not reg.is_revoked("A", "cap.x", admission_id="adm-1")
    # revoke again after un-revoke: same UNIQUE row is updated, not duplicated
    reg.apply_signed(_rv(host, "revoke", 3.0, store="A", cap="cap.x", adm="adm-1"))
    assert reg.is_revoked("A", "cap.x", admission_id="adm-1")
    with sqlite3.connect(reg.path) as c:
        assert c.execute("SELECT COUNT(*) FROM revocations").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM tombstones").fetchone()[0] == 3
    # an unrevoke that is not signed cannot re-admit
    forged = {k: v for k, v in _rv(host, "unrevoke", 4.0, store="A", cap="cap.x", adm="adm-1").items() if k != "sig"}
    with pytest.raises(tl.UnsignedWriteError):
        reg.apply_signed(forged)
    assert reg.is_revoked("A", "cap.x", admission_id="adm-1")


def test_star_sentinel_uniqueness_and_stale_replay(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, cap="cap.x"))  # store/artifact/admission default to '*'
    with sqlite3.connect(reg.path) as c:
        assert c.execute("SELECT store_scope, artifact_digest, admission_id FROM revocations").fetchone() == ("*", "*", "*")
        with pytest.raises(sqlite3.IntegrityError):  # '*' (not NULL) makes the UNIQUE bite
            c.execute("INSERT INTO revocations(store_scope, capability_id, artifact_digest, admission_id,"
                      " state, ts_utc, signature) VALUES ('*','cap.x','*','*','revoked',9,'s')")
        with pytest.raises(sqlite3.IntegrityError):  # NULL ids are not allowed to dodge uniqueness
            c.execute("INSERT INTO revocations(store_scope, capability_id, artifact_digest, admission_id,"
                      " state, ts_utc, signature) VALUES (NULL,'cap.x','*','*','revoked',9,'s')")
    old_revoke = _rv(host, "revoke", 5.0, cap="cap.x")
    reg.apply_signed(_rv(host, "unrevoke", 6.0, cap="cap.x"))
    with pytest.raises(tl.StaleWriteError):  # replaying an older signed revoke is refused
        reg.apply_signed(old_revoke)
    assert not reg.is_revoked("A", "cap.x")
    with pytest.raises(tl.StoreWriteRejected):  # a revocation must name something
        reg.apply_signed(_rv(host, "revoke", 7.0))


def test_artifact_digest_is_matched_before_capability_then_admission(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, cap="cap.x"))
    # an unrevoked artifact row must NOT shadow an active capability revocation
    reg.apply_signed(_rv(host, "unrevoke", 2.0, cap="cap.x", dig="sha256:good"))
    r = reg.check_revocation("A", "cap.x", artifact_digest="sha256:good")
    assert r["matched_by"] == "capability_id" and r["revoked"] is True
    r = reg.check_revocation("A", "cap.x", artifact_digest="sha256:other")
    assert r["matched_by"] == "capability_id" and r["revoked"] is True
    reg.apply_signed(_rv(host, "revoke", 3.0, adm="adm-9"))
    r = reg.check_revocation("A", "cap.fresh", admission_id="adm-9")
    assert r["matched_by"] == "admission_id" and r["revoked"] is True
    # capability tier beats admission tier when both are actively revoked
    r = reg.check_revocation("A", "cap.x", artifact_digest="sha256:other", admission_id="adm-9")
    assert r["matched_by"] == "capability_id" and r["revoked"] is True
    # artifact_digest tier beats both capability and admission when actively revoked
    reg.apply_signed(_rv(host, "revoke", 4.0, dig="sha256:bad"))
    r = reg.check_revocation("A", "cap.x", artifact_digest="sha256:bad", admission_id="adm-9")
    assert r["matched_by"] == "artifact_digest" and r["revoked"] is True


def test_unrevoke_capability_does_not_shadow_narrower_admission_revocation(keys):
    host, _, reg = keys
    reg.apply_signed(_rv(host, "revoke", 1.0, cap="cap.x"))
    reg.apply_signed(_rv(host, "unrevoke", 2.0, cap="cap.x"))
    reg.apply_signed(_rv(host, "revoke", 3.0, adm="adm-9"))
    # Unrevoked cap.x MUST NOT shadow the narrower admission=adm-9 revocation
    refused = reg.authorize("A", "cap.x", "observe", "sha256:ok", "adm-9")
    assert refused["allowed"] is False
    assert refused["revocation"]["revoked"] is True
    assert refused["revocation"]["matched_by"] == "admission_id"
    # A brand-new admission adm-10 is allowed
    allowed = reg.authorize("A", "cap.x", "observe", "sha256:ok", "adm-10")
    assert allowed["allowed"] is True
    assert allowed["revocation"]["revoked"] is False


def test_b5_outcome_spellings_and_unknown_outcome_rejection(keys):
    _, user, reg = keys
    for _ in range(3):
        p = reg.propose_promotion("A", "cap.x")
        reg.grant_promotion(p["proposal_id"], _grant(user, p, 1.0))
    assert reg.level("A", "cap.x") == "act"
    for good in ("accept", "accepted", "edit", "edited"):
        assert reg.record_outcome("A", "cap.x", good) == "act"
    # Exact EpisodeLogger spellings ('reject', 'undo') must demote automatically
    assert reg.record_outcome("A", "cap.x", "reject") == "act_with_undo"
    assert reg.record_outcome("A", "cap.x", "undo") == "propose"
    assert reg.record_outcome("A", "cap.x", "rejected") == "observe"
    with pytest.raises(ValueError):
        reg.record_outcome("A", "cap.x", "typo")
    with pytest.raises(ValueError):
        reg.record_outcome("A", "cap.x", "")


def test_trust_registry_requires_distinct_keys_and_concrete_authorize_ids(tmp_path, keys):
    host, _, reg = keys
    db = tmp_path / "sep.db"
    with pytest.raises(TypeError):
        tl.TrustRegistry(db, host.verifier)  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        tl.TrustRegistry(db, host.verifier, None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        tl.TrustRegistry(db, host.verifier, host.verifier)
    with pytest.raises(ValueError):
        tl.TrustRegistry(db, host.verifier, tl.Ed25519Verifier(host.verifier.public_bytes))

    with pytest.raises(TypeError):
        reg.authorize("A", "cap.x", "observe")  # type: ignore[call-arg]
    for bad_dig, bad_adm in (("", "adm-1"), ("sha256:ok", ""), ("*", "adm-1"), ("sha256:ok", "*"), ("  ", "adm-1")):
        with pytest.raises(ValueError):
            reg.authorize("A", "cap.x", "observe", bad_dig, bad_adm)
    assert reg.authorize("A", "cap.x", "observe", "sha256:ok", "adm-1")["allowed"] is True


def test_generate_host_key_exclusive_and_refuses_symlinks(tmp_path, monkeypatch):
    worker = tmp_path / "worker"
    worker.mkdir()
    forbidden_nested = worker / "nested" / "deep" / "host.pem"
    with pytest.raises(tl.KeyPathRefused):
        tl.generate_host_key(forbidden_nested, forbidden_roots=[worker])
    assert not (worker / "nested").exists()

    key_path = tmp_path / "secure" / "host.pem"
    tl.generate_host_key(key_path, forbidden_roots=[worker])
    with pytest.raises(FileExistsError):  # O_CREAT | O_EXCL refuses overwriting existing key
        tl.generate_host_key(key_path, forbidden_roots=[worker])

    # Refuse symlink paths on both generate and load
    sym_path = tmp_path / "secure" / "link.pem"
    try:
        os.symlink(key_path, sym_path)
    except OSError:
        monkeypatch.setattr(Path, "is_symlink", lambda self: self == sym_path)
    with pytest.raises(tl.KeyPathRefused):
        tl.generate_host_key(sym_path, forbidden_roots=[worker])
    with pytest.raises(tl.KeyPathRefused):
        tl.load_host_key(sym_path, forbidden_roots=[worker])


def _grant(user, proposal, ts):
    return user.sign_grant({"op": "grant_promotion", "proposal_id": proposal["proposal_id"],
                            "store_scope": proposal["store_scope"],
                            "capability_id": proposal["capability_id"],
                            "to_level": proposal["to_level"]}, ts=ts)


def test_promotion_requires_signed_user_grant(keys):
    host, user, reg = keys
    assert reg.level("A", "cap.x") == "observe"
    prop = reg.propose_promotion("A", "cap.x")
    assert prop["to_level"] == "propose" and reg.level("A", "cap.x") == "observe"  # proposal != promotion
    assert reg.propose_promotion("A", "cap.x")["proposal_id"] == prop["proposal_id"]
    with pytest.raises(tl.StoreWriteRejected):
        reg.grant_promotion(prop["proposal_id"], {"payload": {}, "ts": 1.0})  # unsigned
    with pytest.raises(tl.BadSignatureError):  # host/store key cannot stand in for the user
        reg.grant_promotion(prop["proposal_id"], _grant(host, prop, 1.0))
    with pytest.raises(tl.BadSignatureError):  # store-write domain signature is not a grant
        reg.grant_promotion(prop["proposal_id"], user.sign_write(_grant(user, prop, 1.0)["payload"], ts=1.0))
    other = reg.propose_promotion("B", "cap.x")
    with pytest.raises(tl.StoreWriteRejected):  # grant for B's proposal cannot promote A
        reg.grant_promotion(prop["proposal_id"], _grant(user, other, 1.0))
    assert reg.level("A", "cap.x") == "observe"
    reg.grant_promotion(prop["proposal_id"], _grant(user, prop, 2.0))
    assert reg.level("A", "cap.x") == "propose" and reg.level("B", "cap.x") == "observe"
    with pytest.raises(tl.StoreWriteRejected):  # replaying the grant does nothing
        reg.grant_promotion(prop["proposal_id"], _grant(user, prop, 2.0))
    for expect in ("act_with_undo", "act"):
        p = reg.propose_promotion("A", "cap.x")
        assert p["to_level"] == expect
        reg.grant_promotion(p["proposal_id"], _grant(user, p, 3.0))
    assert reg.level("A", "cap.x") == "act"
    with pytest.raises(ValueError):
        reg.propose_promotion("A", "cap.x")
    assert [e["kind"] for e in reg.trust_events("A", "cap.x")] == ["promote"] * 3


def test_single_rejected_or_undone_outcome_demotes_automatically(keys):
    host, user, reg = keys
    for _ in range(3):
        p = reg.propose_promotion("A", "cap.x")
        reg.grant_promotion(p["proposal_id"], _grant(user, p, 1.0))
    reg.propose_promotion("B", "cap.x")
    assert reg.level("A", "cap.x") == "act"
    assert reg.record_outcome("A", "cap.x", "accepted") == "act"  # good outcomes never move it
    assert reg.record_outcome("A", "cap.x", "rejected") == "act_with_undo"  # no signature, no user action
    assert reg.record_outcome("A", "cap.x", "undone") == "propose"
    assert reg.record_outcome("A", "cap.x", "rejected") == "observe"
    assert reg.record_outcome("A", "cap.x", "rejected") == "observe"  # floor
    assert reg.level("B", "cap.x") == "observe"
    kinds = [e["kind"] for e in reg.trust_events("A", "cap.x")]
    assert kinds.count("demote") == 3
    # an old proposal made before a demotion is void
    p = reg.propose_promotion("A", "cap.x")
    reg.record_outcome("A", "cap.x", "rejected")
    assert reg.propose_promotion("A", "cap.x")["proposal_id"] == p["proposal_id"]  # still observe: unchanged
    # authorize combines revocation + level
    reg.apply_signed(_rv(host, "revoke", 9.0, store="A", cap="cap.x"))
    assert reg.authorize("A", "cap.x", "observe", "sha256:abc", "adm-1")["allowed"] is False


# =============================== vram broker ==========================================
def _broker(free=8000, total=16000, fullscreen=False, idle=600.0, device="ok", **kw):
    dev = None if device is None else {"used_mib": total - free, "total_mib": total, "free_mib": free}
    return vb.VramBroker(device_sampler=lambda: dev, consumer_probe=lambda: {"status": "UNAVAILABLE", "consumers": [], "reason": "mock"},
                         fullscreen_probe=lambda: fullscreen, idle_probe=lambda: idle, **kw)


def test_watermark_is_hard_2048_mib():
    assert vb.WATERMARK_MIB == 2048
    assert _broker(watermark_mib=100).watermark_mib == 2048  # callers cannot lower the floor
    d = _broker(free=2047).request_lease("job", 0)
    assert not d["granted"] and d["reason"] == "below_watermark"
    assert _broker(free=2048).request_lease("job", 0)["granted"]
    d = _broker(free=6000).request_lease("job", 4000)  # would leave 2000 MiB
    assert not d["granted"] and d["reason"] == "would_cross_watermark"
    b = _broker(free=6000)
    assert b.request_lease("job", 3952)["granted"]  # leaves exactly 2048
    assert b.held_mib() == 3952
    d = b.request_lease("job2", 1)  # earlier lease already consumed the headroom
    assert not d["granted"] and d["reason"] == "would_cross_watermark"
    assert b.release_lease("job") and b.request_lease("job2", 1)["granted"]
    assert _broker(device=None).request_lease("job", 1)["reason"] == "vram_unknown"  # fail closed
    assert _broker(free=100).request_lease("light", 1, heavy=False)["granted"]


def test_fullscreen_and_idle_yield_cleanly():
    b = _broker(fullscreen=True)
    d = b.request_lease("job", 1000)
    assert not d["granted"] and d["reason"] == "foreground_fullscreen" and b.held_mib() == 0
    busy = _broker(idle=5.0)
    assert busy.request_lease("job", 1000, min_idle_s=60)["reason"] == "user_active"
    assert busy.request_lease("job", 1000)["granted"]  # min_idle_s=0: no idle requirement
    assert _broker(idle=None).request_lease("job", 1000, min_idle_s=60)["reason"] == "user_active"
    y = _broker(free=1500, fullscreen=True).should_yield("job")
    assert y["yield"] and set(y["reasons"]) == {"below_watermark", "foreground_fullscreen"}
    assert not _broker().should_yield("job")["yield"]


def test_baseline_schema_has_six_rows_with_generic_consumer_detection():
    rows = vb.baseline_schema()
    assert [r["row_id"] for r in rows] == [
        "idle/obs_off", "idle/obs_on", "shell/obs_off", "shell/obs_on",
        "shell+gcpu/obs_off", "shell+gcpu/obs_on"]
    assert all(set(vb.BASELINE_FIELDS) == set(r) for r in rows)
    assert all(r["obs_dropped"] and r["consumer_detection"] == "generic" for r in rows)
    assert all(r["status"] == "not_applicable_d_obs" for r in rows if r["obs"] == "obs_on")
    assert all(r["status"] == "pending" for r in rows if r["obs"] == "obs_off")
    assert all(r["used_mib"] is None for r in rows)  # schema only: nothing invented
    assert all("D-OBS" in r["note"] for r in rows if r["obs"] == "obs_on")
    b = _broker(free=9000)
    filled = b.capture_baseline_row(rows[0])
    assert filled["free_mib"] == 9000 and filled["gpu_consumers"] == vb.UNAVAILABLE
    assert rows[0]["free_mib"] is None  # input row untouched
    filled_obs_on = b.capture_baseline_row(rows[1])
    assert filled_obs_on["status"] == "not_applicable_d_obs" and filled_obs_on["consumer_detection"] == "generic"


def test_vram_broker_hardening_race_negative_fullscreen_and_abs_paths(monkeypatch):
    # Negative need_mib rejected on ALL leases (heavy and light)
    b = _broker(free=8000)
    with pytest.raises(ValueError):
        b.request_lease("bad-heavy", -1, heavy=True)
    with pytest.raises(ValueError):
        b.request_lease("bad-light", -500, heavy=False)

    # Unknown fullscreen probe (None) fails closed on heavy leases, allows light leases
    unknown_fs = _broker(free=8000, fullscreen=None)
    dec = unknown_fs.request_lease("heavy-job", 1000, heavy=True)
    assert dec["granted"] is False and dec["reason"] == "fullscreen_unknown"
    assert unknown_fs.request_lease("light-job", 100, heavy=False)["granted"] is True
    y = unknown_fs.should_yield("heavy-job")
    assert y["yield"] is True and "fullscreen_unknown" in y["reasons"]

    # Concurrent request_lease race: 20 threads compete for 4000 MiB headroom (free=6048, watermark=2048)
    n_threads = 20
    barrier = threading.Barrier(n_threads)
    racer = _broker(free=6048, total=16000)
    outcomes = []
    out_lock = threading.Lock()

    def _worker(idx: int):
        barrier.wait()
        d = racer.request_lease(f"t-{idx}", 1000, heavy=True)
        with out_lock:
            outcomes.append(d["granted"])

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert outcomes.count(True) == 4
    assert outcomes.count(False) == n_threads - 4
    assert racer.held_mib() == 4000

    # Absolute System32 paths on Windows and fail-closed when binary missing
    if sys.platform == "win32":
        assert vb.PDH_COMMAND[0] == r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        assert Path(vb.SMI_QUERY[0]).is_absolute()
    monkeypatch.setattr(vb, "_resolve_nvidia_smi", lambda: None)
    assert vb.sample_device_vram() is None


def test_pdh_probe_is_read_only_and_degrades_gracefully():
    cmd = " ".join(vb.PDH_COMMAND)
    assert "Get-Counter" in cmd and vb.PDH_COUNTER in cmd
    for verb in ("Set-", "Remove-", "Stop-", "Start-", "Kill", "New-", "Out-File", "Invoke-"):
        assert verb not in cmd
    parsed = vb.parse_pdh_lines("pid_1234_luid_0x0_0x1_phys_0|1073741824\n"
                                "pid_1234_luid_0x0_0x1_phys_1|1073741824\npid_77_luid_x_phys_0|5242880\njunk\n")
    assert [(p["pid"], p["dedicated_mib"]) for p in parsed] == [(1234, 2048.0), (77, 5.0)]
    live = vb.probe_gpu_consumers()  # real PowerShell PDH read; must never raise or mutate
    assert live["status"] in ("OK", vb.UNAVAILABLE)
    if live["status"] == "OK":
        assert all({"pid", "dedicated_mib"} <= set(c) for c in live["consumers"])
    fs, idle = vb.foreground_fullscreen(), vb.input_idle_seconds()
    assert fs in (True, False, None) and (idle is None or idle >= 0)
    dev = vb.sample_device_vram()
    assert dev is None or dev["free_mib"] <= dev["total_mib"]


# =============================== episodes & reports ===================================
@pytest.fixture()
def user_signer(tmp_path):
    return tl.generate_host_key(tmp_path / "keys" / "user.pem")


def test_twenty_tasks_make_twenty_signed_user_origin_episodes(tmp_path, user_signer):
    log = er.EpisodeLogger(tmp_path / "ep.db", user_signer)
    outcomes = ["accept", "reject", "edit", "undo"]
    for i in range(20):
        o = outcomes[i % 4]
        log.log(f"task-{i}", "cap.mail", o, edit_diff="-a\n+b" if o == "edit" else None, ts=1000.0 + i)
    eps = log.episodes()
    assert len(eps) == 20 and all(e["origin"] == "user" and e["signature"] for e in eps)
    assert {e["outcome"] for e in eps} == set(outcomes)
    assert next(e for e in eps if e["outcome"] == "edit")["edit_diff"] == "-a\n+b"
    assert log.verify_all(user_signer.verifier) == (20, 0)
    with sqlite3.connect(log.path) as c:
        c.execute("UPDATE episodes SET outcome='accept' WHERE episode_id=2")  # tamper
        with pytest.raises(sqlite3.IntegrityError):
            c.execute("INSERT INTO episodes(task_id, capability_id, outcome, origin, ts_utc, signature)"
                      " VALUES ('t','c','accept','agent',1,'s')")
    assert log.verify_all(user_signer.verifier) == (19, 1)
    with pytest.raises(ValueError):
        log.log("t", "c", "maybe")


DAY = 86400.0
T0 = 1_800_000_000.0 - (1_800_000_000.0 % DAY)  # midnight UTC


def test_b16_six_measures_from_recorded_rows(tmp_path, user_signer):
    db = tmp_path / "ep.db"
    log = er.EpisodeLogger(db, user_signer)
    rep = er.GateReporter(db)
    assert all(v is None for k, v in rep.measures().items() if k != "basis")  # empty: no invented numbers
    for i, (ttfo, zero) in enumerate([(10, False), (20, False), (30, True), (40, False)]):
        log.record_mission(f"m{i}", "cap.mail", T0 + i * 100, T0 + i * 100 + ttfo, T0 + i * 100 + 60, zero)
    plan = ["accept"] * 12 + ["edit"] * 4 + ["reject"] * 2 + ["undo"] * 2
    for i, o in enumerate(plan):
        log.log(f"t{i}", "cap.mail", o, ts=T0 + i * 10 + (DAY if i >= 10 else 0))  # two UTC days
    for ts in (T0 + 5, T0 + 6, T0 + 7, T0 + DAY + 5, T0 + DAY + 6, T0 + DAY + 7):
        log.record_interruption(ts)
    m = rep.measures()
    assert m["interventions_per_mission"] == pytest.approx(2.0)  # (4+2+2)/4
    assert m["time_to_first_useful_output_s"] == pytest.approx(25.0)  # median of 10,20,30,40
    assert m["acceptance_rate"] == pytest.approx(0.6)
    assert m["undo_rate"] == pytest.approx(0.1)
    assert m["interruptions_per_day"] == pytest.approx(3.0)
    assert m["zero_model_replay_share"] == pytest.approx(0.25)
    assert m["basis"] == {"episodes": 20, "missions": 4, "interruptions": 6, "days": 2}


def test_b18_weekly_report_speaks_in_under_sixty_seconds(tmp_path, user_signer):
    db = tmp_path / "ep.db"
    log = er.EpisodeLogger(db, user_signer)
    for i in range(40):
        log.log(f"l{i}", f"cap.learned_{i}", "accept", ts=T0 + i)
        log.record_mission(f"z{i}", f"cap.zero_model_{i}", T0 + i, zero_model=True)
    for i in range(12):
        for j in range(3):
            log.log(f"r{i}-{j}", f"cap.retire_me_{i}", "reject" if j % 2 else "undo", ts=T0 + 500 + i * 3 + j)
    out = er.WeeklyReportBuilder(db).build(T0, T0 + 7 * DAY)
    assert set(out) == {"learned", "now_zero_model", "retired", "speech_text", "estimated_seconds", "word_count"}
    assert len(out["learned"]) == 40 and len(out["now_zero_model"]) == 40 and len(out["retired"]) == 12
    assert out["word_count"] == len(out["speech_text"].split()) <= er.MAX_SPEECH_WORDS == 129
    assert out["estimated_seconds"] < 60.0 and out["estimated_seconds"] == pytest.approx(out["word_count"] / 130 * 60, abs=0.1)
    empty = er.WeeklyReportBuilder(tmp_path / "none.db").build(T0, T0 + DAY)
    assert empty["learned"] == [] and empty["word_count"] <= 129 and "Nothing retired" in empty["speech_text"]
    # Boundary: long multi-word capability names must never exceed 129 words (< 60.0 s strictly)
    db2 = tmp_path / "ep_long.db"
    log2 = er.EpisodeLogger(db2, user_signer)
    long_cap = " ".join(f"word{k}" for k in range(30))
    for i in range(6):
        log2.log(f"t{i}", f"{long_cap} item{i}", "accept", ts=T0 + i)
    bounded = er.WeeklyReportBuilder(db2).build(T0, T0 + 7 * DAY)
    assert bounded["word_count"] <= 129 and bounded["estimated_seconds"] < 60.0


# =============================== doctor inventory =====================================
def _tree_snapshot(root: Path) -> dict:
    snap = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            snap[str(p.relative_to(root))] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        else:
            snap[str(p.relative_to(root)) + "/"] = None
    return snap


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def test_doctor_inventory_is_read_only_and_redacts_secrets(tmp_path, monkeypatch):
    src = tmp_path / "src" / "repo"
    src.mkdir(parents=True)
    _git(src, "init", "-q")
    (src / "README.md").write_text("# demo\nsk-LEAKINDOC123456\n")
    (src / "fix.patch").write_text("--- a\n+++ b\n")
    with sqlite3.connect(src / "state.sqlite") as c:
        c.execute("CREATE TABLE t(x)")
        c.execute("INSERT INTO t VALUES (1)")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", "init")
    _git(src, "remote", "add", "origin", "https://user:ghp_SECRETPASS@example.invalid/x.git")
    (src / "dirty.txt").write_text("untracked")
    before = _tree_snapshot(tmp_path / "src")

    seen_env = []
    real_run = subprocess.run

    def spy(cmd, *a, **kw):
        seen_env.append(kw.get("env") or {})
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(doctor_inventory.subprocess, "run", spy)
    out = tmp_path / "out"
    out.mkdir()
    (out / "CURRENT_STATE.md").write_text("# CURRENT_STATE\nhand-written notes\n")
    env = {"OPENAI_API_KEY": "sk-abcdefghijk1234", "MY_PASSWORD": "hunter2", "SVC_TOKEN": "tok123",
           "CLIENT_SECRET": "shh", "PATH": "C:/bin"}
    extra = {"api_key": "sk-extra12345678", "nested": {"token": "abc"}, "note": "see sk-inline123456 ok"}
    s = doctor_inventory.run_inventory([tmp_path / "src"], out, extra_runtime=extra, env=env)
    monkeypatch.undo()
    runtime = (out / "runtime.json").read_text()  # first run: has env + extra secrets to redact
    s2 = doctor_inventory.run_inventory([tmp_path / "src"], out, env=env)  # second run updates in place

    assert (s["repos"], s["dirty_repos"]) == (1, 1) and s == {**s2, "roots": s["roots"]}
    for name in ("paths.csv", "git.csv", "docs-and-patches.csv", "runtime.json", "CURRENT_STATE.md"):
        assert (out / name).is_file()
    git_csv = (out / "git.csv").read_text()
    assert "repo" in git_csv and "ghp_SECRETPASS" not in git_csv and "[REDACTED]" in git_csv
    docs = (out / "docs-and-patches.csv").read_text()
    assert "README.md" in docs and "fix.patch" in docs
    paths = (out / "paths.csv").read_text()
    assert "state.sqlite" in paths and "sqlite_not_opened" in paths
    for leak in ("sk-abcdefghijk1234", "hunter2", "tok123", "shh", "sk-extra12345678", "sk-inline123456", '"abc"'):
        assert leak not in runtime
    assert runtime.count("[REDACTED]") >= 7 and "C:/bin" in runtime
    state = (out / "CURRENT_STATE.md").read_text()
    assert "hand-written notes" in state and state.count(doctor_inventory.BEGIN) == 1
    assert all(e.get("GIT_OPTIONAL_LOCKS") == "0" and e.get("WSL_UTF8") == "1" for e in seen_env if e)
    assert seen_env, "git was never invoked"
    assert _tree_snapshot(tmp_path / "src") == before  # zero mutation, .git included
    with pytest.raises(ValueError):
        doctor_inventory.run_inventory([tmp_path / "src"], tmp_path / "src" / "inside_out")
    assert not (tmp_path / "src" / "inside_out").exists()


def test_doctor_git_hardening_and_expanded_secret_redaction(tmp_path, monkeypatch):
    src = tmp_path / "src" / "repo"
    src.mkdir(parents=True)
    _git(src, "init", "-q")
    (src / "README.md").write_text("# demo\n")
    _git(src, "add", "-A")
    _git(src, "commit", "-q", "-m", "init")
    _git(src, "remote", "add", "origin", "https://ghp_x@github.com/org/repo.git")

    monkeypatch.setenv("GIT_DIR", str(tmp_path / "bogus.git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "bogus_wt"))
    monkeypatch.setenv("GIT_CONFIG_PARAMETERS", "'core.fsmonitor=true'")
    monkeypatch.setenv("GIT_SSH_COMMAND", "echo pwned")

    seen_calls = []
    real_run = subprocess.run

    def spy(cmd, *a, **kw):
        seen_calls.append((list(cmd), dict(kw.get("env") or {})))
        return real_run(cmd, *a, **kw)

    monkeypatch.setattr(doctor_inventory.subprocess, "run", spy)
    out = tmp_path / "out"
    doctor_inventory.run_inventory([tmp_path / "src"], out, env={"SAFE": "ok"})
    monkeypatch.undo()

    assert seen_calls, "git was never invoked"
    for cmd, env in seen_calls:
        assert "-c" in cmd and "core.fsmonitor=false" in cmd
        assert "--no-optional-locks" in cmd
        git_keys = {k.upper() for k in env if k.upper().startswith("GIT_")}
        assert git_keys == {"GIT_OPTIONAL_LOCKS"}
        assert env["GIT_OPTIONAL_LOCKS"] == "0"

    git_csv = (out / "git.csv").read_text()
    assert "ghp_x" not in git_csv and "[REDACTED]" in git_csv

    # Expanded value redaction patterns
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
    samples = {
        "url_token_only": "https://ghp_x@github.com/org/repo.git",
        "url_generic_token": "https://plain_pat_value@github.com/org/repo.git",
        "github_pat": "bearer ghp_AbCdEf123456_xyz done",
        "nvidia_key": "use nvapi-abcDEF_123-456 here",
        "aws_key": "aws AKIAIOSFODNN7EXAMPLE id",
        "jwt_val": f"hdr {jwt} end",
        "clean_ssh": "git@github.com:org/repo.git",
        "clean_https": "https://github.com/org/repo.git",
    }
    redacted = doctor_inventory.redact(samples)
    for leaked in ("ghp_x", "plain_pat_value", "ghp_AbCdEf123456_xyz",
                   "nvapi-abcDEF_123-456", "AKIAIOSFODNN7EXAMPLE", jwt):
        assert leaked not in str(redacted)
    assert redacted["clean_ssh"] == "git@github.com:org/repo.git"
    assert redacted["clean_https"] == "https://github.com/org/repo.git"


def test_charter_section_12_handsfree_h0_on_non_voice_modules():
    for mod in (sl, tl, vb, er, doctor_inventory, _ledger_worker, pkg_init):
        assert mod.HANDSFREE_LEVEL == "H0", f"{mod.__name__} must declare HANDSFREE_LEVEL='H0'"
