"""Tests for Focus 11 Lane 5: W14 Device Pairing / Two-Worker Dispatch & W07b Portable Windows Ops."""
from __future__ import annotations

import hashlib
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scaffold.v4_governance.trust_ladder import BadSignatureError, Ed25519Signer
from scaffold.v4_governance import windows_ops
from scaffold.v4_governance.windows_ops import (
    ExportGuardError,
    ExportRequiredError,
    IntegrityError,
    PortableInstallManager,
    ProtectedPathError,
    RECEIPT_NAME,
    RELEASE_MANIFEST_NAME,
    UnsafeArchiveError,
    is_protected_path,
)
from scaffold.v4_runtime import device_mesh
from scaffold.v4_runtime.device_mesh import (
    CONSUMED_PACKET_RETENTION_S,
    DOMAIN_DEVICE_PAIR,
    DOMAIN_TASK_PACKET,
    DeviceMeshError,
    DeviceMeshStore,
    DeviceRevokedError,
    HARDWARE_NOTE,
    MAX_ALLOWED_SKEW_S,
    PairingError,
    StaleLeaseError,
    StopLatchedError,
    UnsafePathError,
    sign_task_packet,
    verify_task_packet,
)


def _new_signer() -> tuple[Ed25519Signer, str]:
    signer = Ed25519Signer(Ed25519PrivateKey.generate())
    return signer, signer.verifier.public_bytes.hex()


def _pair_device(
    store: DeviceMeshStore,
    *,
    device_id: str = "pixel10-sim-1",
    device_name: str = "Pixel 10 Companion",
    device_role: str = "phone_companion",
    now_ts: float = 1_700_000_000.0,
) -> tuple[Ed25519Signer, str, dict]:
    signer, pub_hex = _new_signer()
    ch = store.issue_pairing_challenge(
        device_name, device_role=device_role, ttl_s=120.0, now_ts=now_ts
    )
    sig = signer.sign(
        DOMAIN_DEVICE_PAIR,
        {"challenge_id": ch["challenge_id"], "device_id": device_id, "nonce": ch["nonce"]},
    )
    paired = store.confirm_pairing(
        ch["challenge_id"], device_id, pub_hex, sig, now_ts=now_ts + 5.0
    )
    return signer, pub_hex, paired


def _build_archive_and_manifest(
    out_dir: Path,
    files: dict[str, bytes],
    *,
    archive_name: str = "hexgenie-portable.tar.gz",
    include_embedded_manifest: bool = True,
    tamper_archive_file: str | None = None,
    extra_unmanifested: tuple[str, bytes] | None = None,
) -> tuple[Path, Path, dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "hexgenie.release.archive.v1",
        "file_count": len(files),
        "files": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())},
    }
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    manifest_path = out_dir / "release.manifest.json"
    manifest_path.write_bytes(manifest_bytes)

    archive_path = out_dir / archive_name
    with tarfile.open(archive_path, mode="w:gz") as tf:
        for rel, content in sorted(files.items()):
            payload = (content + b"CORRUPTED") if rel == tamper_archive_file else content
            info = tarfile.TarInfo(name=rel)
            info.size = len(payload)
            info.mode = 0o644
            tf.addfile(info, io.BytesIO(payload))
        if include_embedded_manifest:
            minfo = tarfile.TarInfo(name=RELEASE_MANIFEST_NAME)
            minfo.size = len(manifest_bytes)
            minfo.mode = 0o644
            tf.addfile(minfo, io.BytesIO(manifest_bytes))
        if extra_unmanifested is not None:
            ename, ebytes = extra_unmanifested
            einfo = tarfile.TarInfo(name=ename)
            einfo.size = len(ebytes)
            einfo.mode = 0o644
            tf.addfile(einfo, io.BytesIO(ebytes))
    return archive_path, manifest_path, manifest


def _make_junction_or_symlink(link_path: Path, target_dir: Path) -> bool:
    """Create a symlink or Windows directory junction; returns False if OS disallows both."""
    try:
        os.symlink(str(target_dir), str(link_path), target_is_directory=True)
        return True
    except OSError:
        if sys.platform == "win32":
            res = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
                capture_output=True,
                check=False,
            )
            return res.returncode == 0
        return False


# ============================================================================================
# Part A: device_mesh.py (RT-X02, RT-X03, RT-X04, D-PHONE)
# ============================================================================================


class TestDeviceMeshProtocol:
    def test_metadata_and_dphone_honesty_contract(self, tmp_path: Path) -> None:
        assert device_mesh.HANDSFREE_LEVEL == "H0"
        assert device_mesh.DATA_CLASS_MAX == "P1"

        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        st = store.status()
        assert st["ok"] is True
        assert st["hardware_tested"] is False
        assert st["hardware_note"] == HARDWARE_NOTE
        assert "Pixel 10" in st["hardware_note"]
        assert "D-PHONE" in st["hardware_note"]
        assert st["devices"] == []
        assert st["workers"] == []
        assert st["leases"] == []

    def test_pairing_challenge_validation_and_m3_enforcement(self, tmp_path: Path) -> None:
        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")

        # M3: actor must be user; guest_mode refused
        with pytest.raises(PermissionError):
            store.issue_pairing_challenge("MyPhone", actor="agent")
        with pytest.raises(PermissionError):
            store.issue_pairing_challenge("MyPhone", guest_mode=True)

        # Invalid device role
        with pytest.raises(ValueError):
            store.issue_pairing_challenge("MyPhone", device_role="admin_root")

        # Invalid TTL values (bool, NaN, inf, out of [1, 600])
        for bad_ttl in (True, False, 0, -10.0, 0.5, 601.0, float("nan"), float("inf"), float("-inf")):
            with pytest.raises(ValueError):
                store.issue_pairing_challenge("MyPhone", ttl_s=bad_ttl)

        # Valid challenge produces 32-byte random hex nonce
        c1 = store.issue_pairing_challenge("Phone A", device_role="phone_companion", ttl_s=120.0, now_ts=1000.0)
        c2 = store.issue_pairing_challenge("TV B", device_role="tv_client", ttl_s=600.0, now_ts=1000.0)
        assert len(c1["nonce"]) == 64
        assert bytes.fromhex(c1["nonce"]) != bytes.fromhex(c2["nonce"])
        assert c1["expires_at"] == 1120.0
        assert c2["expires_at"] == 1600.0

    def test_pairing_confirm_expiry_replay_and_forged_sig(self, tmp_path: Path) -> None:
        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        signer, pub_hex = _new_signer()
        other_signer, _ = _new_signer()

        # 1. Expired challenge must fail
        ch_exp = store.issue_pairing_challenge("Phone Exp", ttl_s=30.0, now_ts=1000.0)
        sig_exp = signer.sign(
            DOMAIN_DEVICE_PAIR,
            {"challenge_id": ch_exp["challenge_id"], "device_id": "dev-exp", "nonce": ch_exp["nonce"]},
        )
        with pytest.raises(PairingError, match="expired"):
            store.confirm_pairing(ch_exp["challenge_id"], "dev-exp", pub_hex, sig_exp, now_ts=1030.1)

        # 2. Forged signature / wrong key / cross-domain signature must fail
        ch = store.issue_pairing_challenge("Phone Main", ttl_s=120.0, now_ts=2000.0)
        forged_sig = other_signer.sign(
            DOMAIN_DEVICE_PAIR,
            {"challenge_id": ch["challenge_id"], "device_id": "dev-main", "nonce": ch["nonce"]},
        )
        with pytest.raises(BadSignatureError):
            store.confirm_pairing(ch["challenge_id"], "dev-main", pub_hex, forged_sig, now_ts=2010.0)

        wrong_domain_sig = signer.sign(
            DOMAIN_TASK_PACKET,
            {"challenge_id": ch["challenge_id"], "device_id": "dev-main", "nonce": ch["nonce"]},
        )
        with pytest.raises(BadSignatureError):
            store.confirm_pairing(ch["challenge_id"], "dev-main", pub_hex, wrong_domain_sig, now_ts=2010.0)

        # M3/guest_mode refused on confirm
        valid_sig = signer.sign(
            DOMAIN_DEVICE_PAIR,
            {"challenge_id": ch["challenge_id"], "device_id": "dev-main", "nonce": ch["nonce"]},
        )
        with pytest.raises(PermissionError):
            store.confirm_pairing(ch["challenge_id"], "dev-main", pub_hex, valid_sig, now_ts=2010.0, actor="worker")
        with pytest.raises(PermissionError):
            store.confirm_pairing(ch["challenge_id"], "dev-main", pub_hex, valid_sig, now_ts=2010.0, guest_mode=True)

        # 3. Valid confirmation succeeds at exact expiry boundary (now <= expires_at)
        res = store.confirm_pairing(ch["challenge_id"], "dev-main", pub_hex, valid_sig, now_ts=2120.0)
        assert res["ok"] is True
        assert res["status"] == "paired"
        assert res["hardware_tested"] is False

        # 4. Single-use replay MUST fail even with fresh valid signature for another device_id
        replay_sig = signer.sign(
            DOMAIN_DEVICE_PAIR,
            {"challenge_id": ch["challenge_id"], "device_id": "dev-replay", "nonce": ch["nonce"]},
        )
        with pytest.raises(PairingError, match="replay"):
            store.confirm_pairing(ch["challenge_id"], "dev-replay", pub_hex, replay_sig, now_ts=2015.0)

    def test_rt_x03_signed_task_packet_and_tamper_detection(self, tmp_path: Path) -> None:
        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        signer, pub_hex, _ = _pair_device(store, device_id="phone-1")
        _, wrong_pub = _new_signer()

        packet = sign_task_packet(
            signer,
            packet_id="pkt-001",
            task_id="task-42",
            step_index=3,
            payload={"action": "summarize", "items": [1, 2, 3]},
            source_device_id="phone-1",
            ts=1_700_000_100.0,
        )
        assert verify_task_packet(packet, pub_hex) is True
        assert verify_task_packet(packet, wrong_pub) is False

        accepted = store.accept_task_packet(packet, now_ts=1_700_000_105.0)
        assert accepted["ok"] is True
        assert accepted["packet_id"] == "pkt-001"

        # Tamper every critical field -> must fail verification
        for field, mutated in (
            ("payload", {"action": "exfiltrate", "items": [1, 2, 3]}),
            ("step_index", 4),
            ("task_id", "task-99"),
            ("packet_id", "pkt-002"),
            ("source_device_id", "phone-2"),
            ("ts", 1_700_000_101.0),
        ):
            tampered = dict(packet)
            tampered[field] = mutated
            assert verify_task_packet(tampered, pub_hex) is False
            if field != "source_device_id":
                with pytest.raises(BadSignatureError):
                    store.accept_task_packet(tampered, now_ts=1_700_000_105.0)

        # Injected extra field must also fail verification
        injected = {**packet, "injected": True}
        assert verify_task_packet(injected, pub_hex) is False

    def test_rt_x03_task_packet_replay_and_timestamp_skew_rejection(self, tmp_path: Path) -> None:
        db_path = tmp_path / "v4_device_mesh.sqlite"
        store = DeviceMeshStore(db_path)
        signer, _, _ = _pair_device(store, device_id="phone-replay", now_ts=1000.0)

        # 1. Expired packet (> max_skew_s in the past) rejected with PairingError
        old_pkt = sign_task_packet(
            signer,
            packet_id="pkt-old",
            task_id="task-1",
            step_index=0,
            payload={"k": 1},
            source_device_id="phone-replay",
            ts=1000.0,
        )
        with pytest.raises(PairingError, match="skew"):
            store.accept_task_packet(old_pkt, now_ts=1300.1, max_skew_s=300.0)

        # 2. Future-skewed packet (> max_skew_s in the future) rejected with PairingError
        future_pkt = sign_task_packet(
            signer,
            packet_id="pkt-future",
            task_id="task-1",
            step_index=0,
            payload={"k": 2},
            source_device_id="phone-replay",
            ts=1600.1,
        )
        with pytest.raises(PairingError, match="skew"):
            store.accept_task_packet(future_pkt, now_ts=1300.0, max_skew_s=300.0)

        # 3. Invalid / bool / non-finite ts rejected with PairingError
        for bad_ts in (True, False, float("nan"), float("inf"), "1000"):
            bad_pkt = dict(old_pkt)
            bad_pkt["ts"] = bad_ts
            with pytest.raises(PairingError, match="timestamp"):
                store.accept_task_packet(bad_pkt, now_ts=1000.0)

        # 4. Valid fresh packet accepted once, then replay rejected (including after reopen)
        fresh_pkt = sign_task_packet(
            signer,
            packet_id="pkt-once",
            task_id="task-1",
            step_index=1,
            payload={"k": 3},
            source_device_id="phone-replay",
            ts=1500.0,
        )
        res = store.accept_task_packet(fresh_pkt, now_ts=1510.0, max_skew_s=300.0)
        assert res["ok"] is True
        assert res["packet_id"] == "pkt-once"

        with pytest.raises(PairingError, match="task packet replay rejected"):
            store.accept_task_packet(fresh_pkt, now_ts=1511.0, max_skew_s=300.0)

        reopened = DeviceMeshStore(db_path)
        with pytest.raises(PairingError, match="task packet replay rejected"):
            reopened.accept_task_packet(fresh_pkt, now_ts=1512.0, max_skew_s=300.0)

    def test_revocation_cancels_active_leases_and_blocks_packets(self, tmp_path: Path) -> None:
        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        signer, _, _ = _pair_device(store, device_id="node-a", device_role="worker_node", now_ts=100.0)

        store.register_worker("worker-a", ["render", "ocr"], device_id="node-a", now_ts=105.0)
        lease = store.dispatch_job("job-rev-1", "sha256:aaa", "render", data_class="P2", lease_ttl_s=60.0, now_ts=110.0)
        assert lease["worker_id"] == "worker-a"

        pkt = sign_task_packet(
            signer,
            packet_id="pkt-before-rev",
            task_id="task-1",
            step_index=0,
            payload={"cmd": "ping"},
            source_device_id="node-a",
            ts=115.0,
        )
        assert store.accept_task_packet(pkt, now_ts=116.0)["ok"] is True

        # M3 enforced on revoke
        with pytest.raises(PermissionError):
            store.revoke_device("node-a", actor="agent")
        with pytest.raises(PermissionError):
            store.revoke_device("node-a", guest_mode=True)

        rev = store.revoke_device("node-a", reason="lost_device", now_ts=120.0)
        assert rev["status"] == "revoked"
        assert rev["already_revoked"] is False
        assert rev["revoked_at"] == 120.0
        assert rev["reason"] == "lost_device"
        assert rev["cancelled_jobs"] == ["job-rev-1"]
        assert rev["revoked_workers"] == ["worker-a"]

        # Re-revoking an already-revoked device is idempotent and does NOT overwrite revoked_at
        rev_again = store.revoke_device("node-a", reason="second_call", now_ts=999.0)
        assert rev_again["ok"] is True
        assert rev_again["status"] == "revoked"
        assert rev_again["already_revoked"] is True
        assert rev_again["revoked_at"] == 120.0
        assert rev_again["reason"] == "lost_device"
        assert rev_again["cancelled_jobs"] == []

        # Cancelled job MUST NOT be revived even when another healthy worker is available
        store.register_worker("worker-healthy-backup", ["render"], now_ts=125.0)
        with pytest.raises(DeviceRevokedError, match="cancelled"):
            store.dispatch_job("job-rev-1", "sha256:aaa", "render", data_class="P2", now_ts=126.0)

        # Future task packets from revoked device are refused
        with pytest.raises(DeviceRevokedError):
            store.accept_task_packet(pkt, now_ts=121.0)

        # Cancelled lease cannot be heartbeated or completed
        with pytest.raises(StaleLeaseError):
            store.heartbeat("job-rev-1", "worker-a", lease["lease_token"], now_ts=121.0)
        with pytest.raises(StaleLeaseError):
            store.complete_job("job-rev-1", "worker-a", lease["lease_token"], "sha256:res", now_ts=122.0)

        # Cannot register new worker bound to revoked or unknown device
        with pytest.raises(DeviceRevokedError):
            store.register_worker("worker-a2", ["render"], device_id="node-a")
        with pytest.raises(PairingError):
            store.register_worker("worker-unpaired", ["render"], device_id="never-paired")

    def test_rt_x04_two_worker_crash_failover_stale_ack_idempotency_and_stop_latch(
        self, tmp_path: Path
    ) -> None:
        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        store.register_worker("worker-a", ["transcribe", "vision"], now_ts=1000.0)
        store.register_worker("worker-b", ["transcribe"], now_ts=1000.0)

        # Stop-latch refuses dispatch and failover
        with pytest.raises(StopLatchedError):
            store.dispatch_job("job-stop", "sha256:111", "transcribe", data_class="P2", stop_latched=True, now_ts=1001.0)
        with pytest.raises(StopLatchedError):
            store.failover_expired_leases(now_ts=1001.0, stop_latched=True)

        # 1. Dispatch job to Worker A (attempt 1)
        lease_a = store.dispatch_job(
            "job-1",
            "sha256:payload1",
            "transcribe",
            data_class="P2",
            lease_ttl_s=30.0,
            preferred_worker_id="worker-a",
            now_ts=1000.0,
        )
        assert lease_a["worker_id"] == "worker-a"
        assert lease_a["attempt"] == 1
        assert lease_a["expires_at"] == 1030.0
        token_a = lease_a["lease_token"]

        # 2. Worker A heartbeats once (extends to 1050.0)
        hb = store.heartbeat("job-1", "worker-a", token_a, extend_s=30.0, now_ts=1020.0)
        assert hb["expires_at"] == 1050.0

        # Failover before expiry does nothing
        early = store.failover_expired_leases(now_ts=1049.0)
        assert early["reassigned_count"] == 0

        # 3. Worker A crashes; after expiry (t=1051.0), failover reassigns strictly to Worker B
        fo = store.failover_expired_leases(now_ts=1051.0)
        assert fo["reassigned_count"] == 1
        reassigned = fo["reassigned"][0]
        assert reassigned["job_id"] == "job-1"
        assert reassigned["previous_worker_id"] == "worker-a"
        assert reassigned["worker_id"] == "worker-b"
        assert reassigned["attempt"] == 2
        token_b = reassigned["lease_token"]
        assert token_b != token_a

        # 4. Crashed Worker A wakes up and sends late heartbeat / late completion -> REJECTED
        with pytest.raises(StaleLeaseError):
            store.heartbeat("job-1", "worker-a", token_a, now_ts=1052.0)
        with pytest.raises(StaleLeaseError):
            store.complete_job("job-1", "worker-a", token_a, "sha256:stale_result", now_ts=1052.0)

        # 5. Worker B completes job cleanly
        done = store.complete_job("job-1", "worker-b", token_b, "sha256:good_result", now_ts=1060.0)
        assert done["ok"] is True
        assert done["state"] == "completed"
        assert done["worker_id"] == "worker-b"
        assert done["attempt"] == 2
        assert done["result_digest"] == "sha256:good_result"

        # 6. Worker A late-ack AFTER Worker B completed is still rejected
        with pytest.raises(StaleLeaseError):
            store.complete_job("job-1", "worker-a", token_a, "sha256:stale_after", now_ts=1061.0)

        # 7. Idempotent zero-duplicate dispatch returns existing completion receipt
        replay = store.dispatch_job("job-1", "sha256:payload1", "transcribe", data_class="P2", now_ts=1070.0)
        assert replay["ok"] is True
        assert replay["idempotent_replay"] is True
        assert replay["state"] == "completed"
        assert replay["worker_id"] == "worker-b"
        assert replay["result_digest"] == "sha256:good_result"
        assert replay["attempt"] == 2

        # 8. Single-worker expiry orphans lease and invalidates token
        solo = store.dispatch_job("job-vision", "sha256:v1", "vision", data_class="P2", lease_ttl_s=10.0, now_ts=2000.0)
        fo_solo = store.failover_expired_leases(now_ts=2015.0)
        assert fo_solo["orphaned_count"] == 1
        assert fo_solo["orphaned"][0]["job_id"] == "job-vision"
        with pytest.raises(StaleLeaseError):
            store.complete_job("job-vision", "worker-a", solo["lease_token"], "sha256:late", now_ts=2016.0)

        # 9. Status payload exposes sanitized leases (no raw lease_token) + D-PHONE honesty
        st = store.status()
        assert st["hardware_tested"] is False
        assert len(st["workers"]) == 2
        assert len(st["leases"]) == 2
        for lrow in st["leases"]:
            assert "lease_token" not in lrow

    def test_symlink_or_junction_db_path_refused(self, tmp_path: Path) -> None:
        real_dir = tmp_path / "real_dir"
        real_dir.mkdir()
        link_dir = tmp_path / "link_dir"
        if not _make_junction_or_symlink(link_dir, real_dir):
            pytest.skip("OS does not permit symlink or directory junction creation")
        with pytest.raises(UnsafePathError):
            DeviceMeshStore(link_dir / "v4_device_mesh.sqlite")

    def test_zero_network_sockets_wal_mode_and_expired_complete_rejection(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def _deny_net(*args, **kwargs):
            raise AssertionError("network socket access forbidden in device_mesh")

        monkeypatch.setattr(socket, "create_connection", _deny_net)
        monkeypatch.setattr(socket.socket, "connect", _deny_net)
        monkeypatch.setattr(socket.socket, "connect_ex", _deny_net)

        db_path = tmp_path / "v4_device_mesh.sqlite"
        store = DeviceMeshStore(db_path)

        # Verify SQLite WAL mode is enabled on disk
        with sqlite3.connect(str(db_path)) as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"

        # Full pairing + task packet + dispatch + expired completion rejection with network disabled
        signer, pub_hex, _ = _pair_device(store, device_id="offline-dev", now_ts=500.0)
        pkt = sign_task_packet(
            signer,
            packet_id="pkt-off-1",
            task_id="t-off",
            step_index=0,
            payload={"ok": True},
            source_device_id="offline-dev",
            ts=510.0,
        )
        assert store.accept_task_packet(pkt, now_ts=515.0)["ok"] is True

        # Cross-domain signature (signed under DOMAIN_DEVICE_PAIR) must fail verify_task_packet
        body = {k: v for k, v in pkt.items() if k != "signature_hex"}
        cross_pkt = {**body, "signature_hex": signer.sign(DOMAIN_DEVICE_PAIR, body)}
        assert verify_task_packet(cross_pkt, pub_hex) is False

        store.register_worker("w1", ["cpu"], device_id="offline-dev", now_ts=520.0)
        lease = store.dispatch_job("job-exp", "sha256:p", "cpu", data_class="P2", lease_ttl_s=10.0, now_ts=525.0)
        # Attempting to complete after expiry (even before failover runs) must raise StaleLeaseError
        with pytest.raises(StaleLeaseError, match="expired"):
            store.complete_job("job-exp", "w1", lease["lease_token"], "sha256:r", now_ts=536.0)

    def test_consumed_packets_bounded_pruning_on_accept(self, tmp_path: Path) -> None:
        db_path = tmp_path / "v4_device_mesh.sqlite"
        store = DeviceMeshStore(db_path)
        signer, _, _ = _pair_device(store, device_id="phone-prune", now_ts=900.0)

        # Accept 3 older packets at t=1000, 1050, 1100 and 1 boundary packet at t=1200
        old_pkts = []
        for idx, ts in enumerate((1000.0, 1050.0, 1100.0)):
            pkt = sign_task_packet(
                signer,
                packet_id=f"pkt-old-{idx}",
                task_id="task-prune",
                step_index=idx,
                payload={"idx": idx},
                source_device_id="phone-prune",
                ts=ts,
            )
            assert store.accept_task_packet(pkt, now_ts=ts + 1.0, max_skew_s=300.0)["ok"] is True
            old_pkts.append(pkt)

        boundary_pkt = sign_task_packet(
            signer,
            packet_id="pkt-boundary",
            task_id="task-prune",
            step_index=3,
            payload={"idx": 3},
            source_device_id="phone-prune",
            ts=1200.0,
        )
        assert store.accept_task_packet(boundary_pkt, now_ts=1205.0, max_skew_s=300.0)["ok"] is True

        # Confirm all 4 rows currently exist
        with sqlite3.connect(str(db_path)) as conn:
            before_ids = {
                r[0] for r in conn.execute("SELECT packet_id FROM consumed_packets").fetchall()
            }
        assert before_ids == {"pkt-old-0", "pkt-old-1", "pkt-old-2", "pkt-boundary"}

        # Accept a fresh packet at now_ts=1200.0 + CONSUMED_PACKET_RETENTION_S -> cutoff is 1200.0
        # Rows strictly older than 1200.0 MUST be pruned; boundary (1200.0) and fresh kept!
        prune_now = 1200.0 + CONSUMED_PACKET_RETENTION_S
        fresh_pkt = sign_task_packet(
            signer,
            packet_id="pkt-fresh",
            task_id="task-prune",
            step_index=4,
            payload={"idx": 4},
            source_device_id="phone-prune",
            ts=prune_now - 5.0,
        )
        assert store.accept_task_packet(fresh_pkt, now_ts=prune_now, max_skew_s=300.0)["ok"] is True

        with sqlite3.connect(str(db_path)) as conn:
            after_ids = {
                r[0] for r in conn.execute("SELECT packet_id FROM consumed_packets").fetchall()
            }
        assert after_ids == {"pkt-boundary", "pkt-fresh"}

        # Boundary packet still cannot be replayed at t=1500.0 (within 300s skew)
        with pytest.raises(PairingError, match="task packet replay rejected"):
            store.accept_task_packet(boundary_pkt, now_ts=1500.0, max_skew_s=300.0)

        # Pruned old packet still cannot be replayed because it fails skew validation
        with pytest.raises(PairingError, match="skew"):
            store.accept_task_packet(old_pkts[0], now_ts=prune_now, max_skew_s=300.0)

    def test_consumed_packets_fixed_retention_blocks_max_skew_zero_replay_attack(
        self, tmp_path: Path
    ) -> None:
        assert CONSUMED_PACKET_RETENTION_S == 3600.0
        assert MAX_ALLOWED_SKEW_S == 900.0

        db_path = tmp_path / "v4_device_mesh.sqlite"
        store = DeviceMeshStore(db_path)
        signer, _, _ = _pair_device(store, device_id="phone-skew0", now_ts=900.0)

        # 1. Accept victim packet at t=1000.0
        victim_pkt = sign_task_packet(
            signer,
            packet_id="pkt-victim",
            task_id="task-skew",
            step_index=0,
            payload={"cmd": "run"},
            source_device_id="phone-skew0",
            ts=1000.0,
        )
        assert store.accept_task_packet(victim_pkt, now_ts=1005.0, max_skew_s=300.0)["ok"] is True

        # 2. A second call with max_skew_s=0.0 MUST NOT prune pkt-victim from consumed_packets
        tight_pkt = sign_task_packet(
            signer,
            packet_id="pkt-tight",
            task_id="task-skew",
            step_index=1,
            payload={"cmd": "ping"},
            source_device_id="phone-skew0",
            ts=1100.0,
        )
        assert store.accept_task_packet(tight_pkt, now_ts=1100.0, max_skew_s=0.0)["ok"] is True

        with sqlite3.connect(str(db_path)) as conn:
            kept_ids = {
                r[0] for r in conn.execute("SELECT packet_id FROM consumed_packets").fetchall()
            }
        assert "pkt-victim" in kept_ids

        # 3. Replaying pkt-victim under max_skew_s=300.0 MUST STILL be rejected as a replay!
        with pytest.raises(PairingError, match="task packet replay rejected"):
            store.accept_task_packet(victim_pkt, now_ts=1101.0, max_skew_s=300.0)

        # 4. Out-of-range / NaN / Inf / bool max_skew_s MUST raise ValueError
        for bad_skew in (-0.1, MAX_ALLOWED_SKEW_S + 0.1, 3600.0, float("nan"), float("inf"), float("-inf"), True, False):
            with pytest.raises(ValueError, match="max_skew_s"):
                store.accept_task_packet(tight_pkt, now_ts=1100.0, max_skew_s=bad_skew)  # type: ignore[arg-type]

        # 5. Upper boundary max_skew_s == MAX_ALLOWED_SKEW_S is accepted
        upper_pkt = sign_task_packet(
            signer,
            packet_id="pkt-upper-bound",
            task_id="task-skew",
            step_index=2,
            payload={"cmd": "ok"},
            source_device_id="phone-skew0",
            ts=1100.0,
        )
        assert store.accept_task_packet(upper_pkt, now_ts=2000.0, max_skew_s=MAX_ALLOWED_SKEW_S)["ok"] is True


# ============================================================================================
# Part B: windows_ops.py (W07b, U22, T48, AX15, B17)
# ============================================================================================


class TestPortableWindowsOps:
    def test_metadata_and_protected_root_refusals(self, tmp_path: Path) -> None:
        assert windows_ops.HANDSFREE_LEVEL == "H0"
        assert windows_ops.DATA_CLASS_MAX == "P0"

        protected_samples = [
            r"C:\Program Files\HexGenie",
            r"C:\Program Files (x86)\HexGenie",
            r"C:\Windows\System32\HexGenie",
            r"HKLM\Software\HexGenie",
            r"HKEY_CURRENT_USER\Software\HexGenie",
            r"D:\MOM Inc.\portable",
            r"D:\MOM-Postiz\portable",
            r"D:\work\apps\alarm\portable",
            r"D:\.git\objects",
            r"D:\b2\portable",
            r"D:\foo\b3\portable",
            r"D:\b4\portable",
            r"C:\\",
            r"D:\\",
            # Rev 2 Blocking-1 bypass probes (extended prefix, UNC, trailing space/dot, GLOBALROOT, device, NUL/ctrl)
            r"\\?\C:\Windows\Temp\hx",
            r"\\?\C:\Program Files\hx",
            r"\\localhost\C$\Windows\Temp\hx",
            r"C:\Windows \Temp\hx",
            r"\\?\GLOBALROOT\Device\HarddiskVolume3\Windows\Temp",
            r"\\?\UNC\localhost\C$\Windows\Temp\hx",
            r"//server/share/portable",
            r"\\.\PhysicalDrive0",
            r"\\.\C:\Windows\Temp\hx",
            r"C:\Windows.\Temp\hx",
            r"C:\Program Files .\hx",
            "D:\\safe\\dir\x00evil",
            "D:\\safe\\dir\n",
        ]
        for bad in protected_samples:
            assert is_protected_path(bad) is True, f"expected protected: {bad!r}"

        # Safe temp folder is NOT protected
        safe_target = tmp_path / "portable_app"
        assert is_protected_path(safe_target) is False

        # Archive + manifest for install refusal tests
        archive, manifest, _ = _build_archive_and_manifest(
            tmp_path / "dist",
            {"app/main.py": b"print('hi')\n"},
        )
        mgr = PortableInstallManager()
        for bad in (
            r"C:\Program Files\HexGenie",
            r"C:\Windows\HexGenie",
            r"HKEY_LOCAL_MACHINE\Software\HexGenie",
            r"D:\MOM Inc.\HexGenie",
            r"D:\MOM-Postiz\HexGenie",
            r"D:\workspace\apps\alarm\HexGenie",
            r"D:\.git\HexGenie",
            r"D:\b2\HexGenie",
            r"\\?\C:\Windows\Temp\hx",
            r"\\?\C:\Program Files\hx",
            r"\\localhost\C$\Windows\Temp\hx",
            r"C:\Windows \Temp\hx",
            r"\\?\GLOBALROOT\Device\HarddiskVolume3\Windows\Temp",
            r"\\?\UNC\localhost\C$\Windows\Temp\hx",
            r"//server/share/portable",
            r"\\.\C:\Windows\Temp\hx",
            "D:\\safe\\bad\x00path",
            "D:\\safe\\bad\tpath",
            str(tmp_path / "safe" / ".." / "escape"),
        ):
            with pytest.raises(ProtectedPathError):
                mgr.install_from_archive(archive, manifest, bad)

    def test_archive_size_and_member_caps_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        mgr = PortableInstallManager()
        dist = tmp_path / "dist"
        target = tmp_path / "never_installed"

        # 1. Archive file exceeding MAX_ARCHIVE_BYTES refused before reading
        arch_big, man_big, _ = _build_archive_and_manifest(
            dist / "big_arch", {"app/data.bin": b"A" * 4096}
        )
        monkeypatch.setattr(windows_ops, "MAX_ARCHIVE_BYTES", 64)
        with pytest.raises(UnsafeArchiveError, match="MAX_ARCHIVE_BYTES"):
            mgr.install_from_archive(arch_big, man_big, target)
        assert not target.exists()

        # 2. Single member exceeding MAX_MEMBER_BYTES refused before extraction
        monkeypatch.setattr(windows_ops, "MAX_ARCHIVE_BYTES", 1024 * 1024)
        monkeypatch.setattr(windows_ops, "MAX_MEMBER_BYTES", 512)
        arch_mem, man_mem, _ = _build_archive_and_manifest(
            dist / "big_member", {"app/blob.bin": b"B" * 2048}
        )
        with pytest.raises(UnsafeArchiveError, match="MAX_MEMBER_BYTES"):
            mgr.install_from_archive(arch_mem, man_mem, target)
        assert not target.exists()

        # 3. Member count exceeding MAX_MEMBER_COUNT refused
        monkeypatch.setattr(windows_ops, "MAX_MEMBER_BYTES", 1024 * 1024)
        monkeypatch.setattr(windows_ops, "MAX_MEMBER_COUNT", 3)
        many_files = {f"app/f{i}.txt": f"v{i}".encode("utf-8") for i in range(5)}
        arch_many, man_many, _ = _build_archive_and_manifest(dist / "many", many_files)
        with pytest.raises(UnsafeArchiveError, match="MAX_MEMBER_COUNT"):
            mgr.install_from_archive(arch_many, man_many, target)
        assert not target.exists()

    def test_unsafe_archive_entries_and_integrity_failures_refused(self, tmp_path: Path) -> None:
        mgr = PortableInstallManager()
        dist = tmp_path / "dist"
        dist.mkdir()

        # 1. Path traversal inside tar
        trav_tar = dist / "traversal.tar.gz"
        with tarfile.open(trav_tar, "w:gz") as tf:
            info = tarfile.TarInfo(name="../evil.txt")
            data = b"pwn"
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        man_ok = dist / "man_ok.json"
        man_ok.write_text(
            json.dumps({"files": {"good.txt": hashlib.sha256(b"ok").hexdigest()}}),
            encoding="utf-8",
        )
        target = tmp_path / "install_never_created"
        with pytest.raises(UnsafeArchiveError):
            mgr.install_from_archive(trav_tar, man_ok, target)
        assert not target.exists()

        # 2. Symlink entry inside tar
        sym_tar = dist / "symlink.tar.gz"
        with tarfile.open(sym_tar, "w:gz") as tf:
            sinfo = tarfile.TarInfo(name="link_out")
            sinfo.type = tarfile.SYMTYPE
            sinfo.linkname = "/etc/passwd"
            tf.addfile(sinfo)
        with pytest.raises(UnsafeArchiveError):
            mgr.install_from_archive(sym_tar, man_ok, target)
        assert not target.exists()

        # 3. Drive-letter path inside tar
        drv_tar = dist / "drive.tar.gz"
        with tarfile.open(drv_tar, "w:gz") as tf:
            dinfo = tarfile.TarInfo(name="C:/Windows/evil.dll")
            dinfo.size = 3
            tf.addfile(dinfo, io.BytesIO(b"bad"))
        with pytest.raises(UnsafeArchiveError):
            mgr.install_from_archive(drv_tar, man_ok, target)
        assert not target.exists()

        # 4. SHA-256 mismatch against manifest
        bad_arch, bad_man, _ = _build_archive_and_manifest(
            dist / "tampered",
            {"app/core.py": b"v1"},
            tamper_archive_file="app/core.py",
        )
        with pytest.raises(IntegrityError):
            mgr.install_from_archive(bad_arch, bad_man, target)
        assert not target.exists()

        # 5. Unmanifested extra file in archive
        extra_arch, extra_man, _ = _build_archive_and_manifest(
            dist / "extra",
            {"app/core.py": b"v1"},
            extra_unmanifested=("app/backdoor.py", b"evil"),
        )
        with pytest.raises(IntegrityError):
            mgr.install_from_archive(extra_arch, extra_man, target)
        assert not target.exists()

    def test_full_lifecycle_install_verify_corrupt_repair_and_b17_uninstall(
        self, tmp_path: Path
    ) -> None:
        files = {
            "bin/hexgenie.py": b"def main():\n    return 'ok'\n",
            "config/defaults.json": b'{"mode":"portable"}\n',
            "docs/README.txt": b"HexGenie Portable Edition\n",
        }
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "HexGeniePortable"
        data_dir = tmp_path / "HexGenieUserData"

        mgr = PortableInstallManager()
        # Before install: read-only status says not installed
        pre_status = mgr.get_install_status(target_dir)
        assert pre_status["ok"] is True
        assert pre_status["installed"] is False
        assert pre_status["registry_writes"] == 0

        # 1. Install
        inst = mgr.install_from_archive(archive, manifest, target_dir, data_dir=data_dir)
        assert inst["ok"] is True
        assert inst["installed_count"] == 3
        assert inst["registry_writes"] == 0
        assert inst["privileged_ops"] == 0
        assert (target_dir / RECEIPT_NAME).is_file()

        # Populate user data in data_dir (must survive repair & preserve_user_data uninstall)
        user_note = data_dir / "notes" / "journal.txt"
        user_note.parent.mkdir(parents=True, exist_ok=True)
        user_note.write_text("precious user journal", encoding="utf-8")

        # 2. Verify clean install & status endpoint summary
        ver = mgr.verify_install(target_dir)
        assert ver == {"ok": True, "missing": [], "corrupted": [], "extra": [], "verified_count": 3}

        st = mgr.get_install_status()
        assert st["installed"] is True
        assert st["verified"] is True
        assert st["file_count"] == 3
        assert st["portable"] is True

        # 3. Corrupt one file, delete another, leave third healthy, plus test extra detection
        healthy_path = target_dir / "docs" / "README.txt"
        os.utime(healthy_path, (1_700_000_000, 1_700_000_000))
        healthy_mtime_before = healthy_path.stat().st_mtime

        (target_dir / "bin" / "hexgenie.py").write_bytes(b"CORRUPTED BY BITFLIP")
        (target_dir / "config" / "defaults.json").unlink()
        rogue = target_dir / "bin" / "stray.tmp"
        rogue.write_text("rogue", encoding="utf-8")

        ver_broken = mgr.verify_install(target_dir)
        assert ver_broken["ok"] is False
        assert ver_broken["corrupted"] == ["bin/hexgenie.py"]
        assert ver_broken["missing"] == ["config/defaults.json"]
        assert ver_broken["extra"] == ["bin/stray.tmp"]
        assert ver_broken["verified_count"] == 1

        # Remove rogue file and run repair: restores ONLY the 2 damaged/missing files
        rogue.unlink()
        rep = mgr.repair_install(archive, manifest, target_dir)
        assert rep["ok"] is True
        assert rep["repaired_files"] == ["bin/hexgenie.py", "config/defaults.json"]
        assert rep["untouched_files"] == ["docs/README.txt"]
        assert rep["verified_count"] == 3
        # Healthy file was not overwritten
        assert healthy_path.stat().st_mtime == healthy_mtime_before
        # User data completely untouched
        assert user_note.read_text(encoding="utf-8") == "precious user journal"

        ver_after = mgr.verify_install(target_dir)
        assert ver_after["ok"] is True
        assert ver_after["verified_count"] == 3

        # 4. B17 graceful-exit safety: refuse unexported user-data wipe
        with pytest.raises(ExportRequiredError):
            mgr.uninstall(target_dir, preserve_user_data=False, export_verified=False)
        assert (target_dir / "bin" / "hexgenie.py").is_file()
        assert user_note.is_file()

        # 5. Clean uninstall preserving user data -> 0 orphans, target_dir removed, data_dir intact
        un = mgr.uninstall(target_dir, preserve_user_data=True)
        assert un["ok"] is True
        assert un["orphans"] == []
        assert un["removed_count"] == 3
        assert un["user_data_preserved"] is True
        assert un["target_dir_removed"] is True
        assert not target_dir.exists()
        assert user_note.read_text(encoding="utf-8") == "precious user journal"

        post_status = mgr.get_install_status(target_dir)
        assert post_status["installed"] is False
        assert post_status["verified"] is False

    def test_uninstall_with_verified_export_and_nested_data_dir(self, tmp_path: Path) -> None:
        files = {"app/run.py": b"print(1)\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "NestedPortable"
        nested_data = target_dir / "user_data"

        mgr = PortableInstallManager(target_dir, data_dir=nested_data)
        mgr.install_from_archive(archive, manifest, target_dir, data_dir=nested_data)
        (nested_data / "prefs.json").write_text('{"theme":"dark"}', encoding="utf-8")

        # Verify ignores nested user_data (does not flag as extra)
        ver = mgr.verify_install(target_dir)
        assert ver["ok"] is True
        assert ver["extra"] == []

        # B17 forged boolean alone (export_verified=True without on-disk export_receipt_path) MUST fail
        with pytest.raises(ExportRequiredError):
            mgr.uninstall(target_dir, preserve_user_data=False, export_verified=True)
        assert (nested_data / "prefs.json").is_file()

        # Non-existent or tampered export receipt MUST fail
        missing_receipt = tmp_path / "no_such_receipt.json"
        with pytest.raises(ExportRequiredError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=missing_receipt,
            )

        export_dir = tmp_path / "b17_export"
        export_dir.mkdir()
        exported_prefs = export_dir / "prefs.json"
        exported_prefs.write_text('{"theme":"dark"}', encoding="utf-8")
        bad_manifest = export_dir / "bad_manifest.json"
        bad_manifest.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {"prefs.json": "0" * 64},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ExportRequiredError, match="SHA-256 mismatch"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=bad_manifest,
            )
        assert (nested_data / "prefs.json").is_file()

        # Valid on-disk export receipt with verified digest succeeds cleanly
        good_manifest = export_dir / "manifest.json"
        good_manifest.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {
                    "prefs.json": hashlib.sha256(exported_prefs.read_bytes()).hexdigest(),
                },
            }),
            encoding="utf-8",
        )
        # export_verified=False still fails even with a valid receipt
        with pytest.raises(ExportRequiredError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=False,
                export_receipt_path=good_manifest,
            )

        un = mgr.uninstall(
            target_dir,
            preserve_user_data=False,
            export_verified=True,
            export_receipt_path=good_manifest,
        )
        assert un["ok"] is True
        assert un["orphans"] == []
        assert un["user_data_removed"] is True
        assert not nested_data.exists()
        assert not target_dir.exists()

    def test_uninstall_refuses_tampered_data_dir_outside_target_dir(self, tmp_path: Path) -> None:
        files = {"app/run.py": b"print(1)\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "PortableApp"
        victim_dir = tmp_path / "PreciousOutsideFolder"
        victim_dir.mkdir()
        victim_file = victim_dir / "keep_me.txt"
        victim_file.write_text("do not delete", encoding="utf-8")

        mgr = PortableInstallManager()
        mgr.install_from_archive(archive, manifest, target_dir)

        # Tamper install_receipt.json so data_dir points outside target_dir
        receipt_path = target_dir / RECEIPT_NAME
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["data_dir"] = str(victim_dir)
        receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

        # Even with a valid B17 export receipt (with a real hashed file), uninstall MUST refuse deleting outside data_dir
        export_dir = tmp_path / "valid_b17_export"
        export_dir.mkdir()
        exported_blob = export_dir / "snapshot.json"
        exported_blob.write_text('{"exported":true}', encoding="utf-8")
        export_receipt = export_dir / "verified_export.json"
        export_receipt.write_text(
            json.dumps({
                "verify": {"ok": True},
                "files": {
                    "snapshot.json": hashlib.sha256(exported_blob.read_bytes()).hexdigest(),
                },
            }),
            encoding="utf-8",
        )

        with pytest.raises(ProtectedPathError, match="outside target_dir"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=export_receipt,
            )
        # Fail-closed: neither victim_dir nor installed files were deleted
        assert victim_file.read_text(encoding="utf-8") == "do not delete"
        assert (target_dir / "app" / "run.py").is_file()

    def test_b17_export_receipt_hardening_requires_real_recomputed_sha256(
        self, tmp_path: Path
    ) -> None:
        files = {"app/run.py": b"print(1)\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "HardenedPortable"
        nested_data = target_dir / "user_data"

        mgr = PortableInstallManager(target_dir, data_dir=nested_data)
        mgr.install_from_archive(archive, manifest, target_dir, data_dir=nested_data)
        (nested_data / "prefs.json").write_text('{"theme":"calm"}', encoding="utf-8")

        exp_dir = tmp_path / "exports"
        exp_dir.mkdir()
        real_export_file = exp_dir / "prefs.json"
        real_export_file.write_text('{"theme":"calm"}', encoding="utf-8")
        real_sha = hashlib.sha256(real_export_file.read_bytes()).hexdigest()

        outside_file = tmp_path / "outside.json"
        outside_file.write_text('{"outside":true}', encoding="utf-8")
        outside_sha = hashlib.sha256(outside_file.read_bytes()).hexdigest()

        # 1. Bare {"verify":{"ok":true}} with no verified file digests MUST be rejected
        bare_verify = exp_dir / "bare_verify.json"
        bare_verify.write_text(json.dumps({"verify": {"ok": True}}), encoding="utf-8")
        with pytest.raises(ExportRequiredError, match="verify at least one"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=bare_verify,
            )

        # 2. ok=True + sha256 without an on-disk file path MUST be rejected
        bare_sha = exp_dir / "bare_sha.json"
        bare_sha.write_text(json.dumps({"ok": True, "sha256": real_sha}), encoding="utf-8")
        with pytest.raises(ExportRequiredError, match="verify at least one"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=bare_sha,
            )

        # 3. String-only unhashed entries in 'files' (nonexistent OR existing) MUST be rejected
        for name, payload in (
            ("str_nonexistent.json", {"schema": "hexgenie.export.v1", "files": ["ghost.json"]}),
            ("str_unhashed.json", {"schema": "hexgenie.export.v1", "files": ["prefs.json"]}),
            (
                "dict_missing_sha.json",
                {"schema": "hexgenie.export.v1", "files": [{"path": "prefs.json"}]},
            ),
            (
                "outside_abs.json",
                {"ok": True, "sha256": outside_sha, "export_path": str(outside_file)},
            ),
        ):
            bad_receipt = exp_dir / name
            bad_receipt.write_text(json.dumps(payload), encoding="utf-8")
            with pytest.raises(ExportRequiredError):
                mgr.uninstall(
                    target_dir,
                    preserve_user_data=False,
                    export_verified=True,
                    export_receipt_path=bad_receipt,
                )

        # User data must still be completely intact after all rejected attempts
        assert (nested_data / "prefs.json").is_file()

        # 4. Valid list-of-dicts with real on-disk file + matching SHA-256 succeeds
        good_list_receipt = exp_dir / "good_list.json"
        good_list_receipt.write_text(
            json.dumps({
                "verify": {"ok": True},
                "files": [{"path": "prefs.json", "sha256": real_sha}],
            }),
            encoding="utf-8",
        )
        res = mgr.uninstall(
            target_dir,
            preserve_user_data=False,
            export_verified=True,
            export_receipt_path=good_list_receipt,
        )
        assert res["ok"] is True
        assert res["user_data_removed"] is True
        assert not target_dir.exists()

    def test_symlink_target_dir_refused(self, tmp_path: Path) -> None:
        real_dir = tmp_path / "real_target"
        real_dir.mkdir()
        link_dir = tmp_path / "link_target"
        if not _make_junction_or_symlink(link_dir, real_dir):
            pytest.skip("OS does not permit symlink or directory junction creation")
        archive, manifest, _ = _build_archive_and_manifest(
            tmp_path / "dist", {"app/run.py": b"x\n"}
        )
        mgr = PortableInstallManager()
        with pytest.raises(ProtectedPathError):
            mgr.install_from_archive(archive, manifest, link_dir)

    def test_repair_restores_deleted_receipt_without_overwriting_healthy_files(
        self, tmp_path: Path
    ) -> None:
        files = {
            "app/a.py": b"alpha\n",
            "app/b.py": b"beta\n",
        }
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "PortableReceiptRepair"
        data_dir = tmp_path / "UserDataKeep"

        mgr = PortableInstallManager()
        mgr.install_from_archive(archive, manifest, target_dir, data_dir=data_dir)
        (data_dir / "save.db").write_bytes(b"userdata")

        # Delete receipt and corrupt only app/b.py
        (target_dir / RECEIPT_NAME).unlink()
        (target_dir / "app" / "b.py").write_bytes(b"corrupt")

        ver_missing_receipt = mgr.verify_install(target_dir)
        assert ver_missing_receipt["ok"] is False
        assert ver_missing_receipt["error"] == "missing_or_invalid_receipt"

        rep = mgr.repair_install(archive, manifest, target_dir)
        assert rep["ok"] is True
        assert rep["repaired_files"] == ["app/b.py"]
        assert rep["untouched_files"] == ["app/a.py"]
        assert (target_dir / RECEIPT_NAME).is_file()
        assert (data_dir / "save.db").read_bytes() == b"userdata"

    def test_b17_preflight_scan_junction_in_data_dir_leaves_app_untouched(
        self, tmp_path: Path
    ) -> None:
        files = {"app/run.py": b"print('keep')\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "PreflightPortable"
        nested_data = target_dir / "user_data"

        mgr = PortableInstallManager(target_dir, data_dir=nested_data)
        mgr.install_from_archive(archive, manifest, target_dir, data_dir=nested_data)
        prefs_file = nested_data / "prefs.json"
        prefs_file.write_text('{"theme":"calm"}', encoding="utf-8")

        outside_victim = tmp_path / "OutsideTarget"
        outside_victim.mkdir()
        (outside_victim / "secret.txt").write_text("do not touch", encoding="utf-8")

        junction_in_data = nested_data / "linked_sub"
        if not _make_junction_or_symlink(junction_in_data, outside_victim):
            pytest.skip("OS does not permit symlink or directory junction creation")

        # Valid external B17 export receipt covering prefs.json
        ext_export = tmp_path / "external_export"
        ext_export.mkdir()
        exp_prefs = ext_export / "prefs.json"
        exp_prefs.write_bytes(prefs_file.read_bytes())
        exp_receipt = ext_export / "manifest.json"
        exp_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {"prefs.json": hashlib.sha256(exp_prefs.read_bytes()).hexdigest()},
            }),
            encoding="utf-8",
        )

        # Important #1: uninstall with remove_data (preserve_user_data=False) MUST fail pre-flight
        # BEFORE deleting app/run.py, install_receipt.json, or any file in data_dir.
        with pytest.raises(ProtectedPathError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=exp_receipt,
            )
        assert (target_dir / "app" / "run.py").read_bytes() == b"print('keep')\n"
        assert (target_dir / RECEIPT_NAME).is_file()
        assert prefs_file.is_file()
        assert (outside_victim / "secret.txt").read_text(encoding="utf-8") == "do not touch"

        # Also pre-flight refuses preserve_user_data=True before deleting app/run.py
        with pytest.raises(ProtectedPathError):
            mgr.uninstall(target_dir, preserve_user_data=True)
        assert (target_dir / "app" / "run.py").read_bytes() == b"print('keep')\n"
        assert (target_dir / RECEIPT_NAME).is_file()

    def test_b17_refuses_export_receipt_or_files_inside_target_or_data_dir(
        self, tmp_path: Path
    ) -> None:
        files = {"app/run.py": b"print(1)\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "SelfBackupPortable"
        nested_data = target_dir / "user_data"

        mgr = PortableInstallManager(target_dir, data_dir=nested_data)
        mgr.install_from_archive(archive, manifest, target_dir, data_dir=nested_data)
        prefs_file = nested_data / "prefs.json"
        prefs_file.write_text('{"theme":"calm"}', encoding="utf-8")
        prefs_sha = hashlib.sha256(prefs_file.read_bytes()).hexdigest()

        # 1. Export receipt inside data_dir MUST be refused (Blocking #6)
        in_data_receipt = nested_data / "export_manifest.json"
        in_data_receipt.write_text(
            json.dumps({"schema": "hexgenie.export.v1", "files": {"prefs.json": prefs_sha}}),
            encoding="utf-8",
        )
        with pytest.raises(ProtectedPathError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=in_data_receipt,
            )
        assert (target_dir / "app" / "run.py").is_file()
        assert prefs_file.is_file()
        in_data_receipt.unlink()

        # 2. Export receipt inside target_dir (separate backup subdir) MUST be refused (Blocking #6)
        in_target_dir = target_dir / "backup"
        in_target_dir.mkdir()
        (in_target_dir / "prefs.json").write_bytes(prefs_file.read_bytes())
        in_target_receipt = in_target_dir / "manifest.json"
        in_target_receipt.write_text(
            json.dumps({"schema": "hexgenie.export.v1", "files": {"prefs.json": prefs_sha}}),
            encoding="utf-8",
        )
        with pytest.raises(ProtectedPathError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=in_target_receipt,
            )
        assert (target_dir / "app" / "run.py").is_file()
        assert prefs_file.is_file()

        # 3. Receipt in parent dir referencing exported file inside target_dir/data_dir MUST be refused
        parent_receipt = tmp_path / "sneaky_manifest.json"
        parent_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {"SelfBackupPortable/user_data/prefs.json": prefs_sha},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ProtectedPathError):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=parent_receipt,
            )
        assert (target_dir / "app" / "run.py").is_file()
        assert prefs_file.is_file()

    def test_b17_refuses_unrelated_incomplete_or_mismatched_export_receipt(
        self, tmp_path: Path
    ) -> None:
        files = {"app/run.py": b"print(1)\n"}
        archive, manifest, _ = _build_archive_and_manifest(tmp_path / "dist", files)
        target_dir = tmp_path / "BoundExportPortable"
        nested_data = target_dir / "user_data"

        mgr = PortableInstallManager(target_dir, data_dir=nested_data)
        inst = mgr.install_from_archive(archive, manifest, target_dir, data_dir=nested_data)
        install_id = inst["install_id"]

        prefs_file = nested_data / "prefs.json"
        prefs_file.write_text('{"theme":"calm"}', encoding="utf-8")
        diary_file = nested_data / "journal" / "diary.txt"
        diary_file.parent.mkdir(parents=True, exist_ok=True)
        diary_file.write_text("private user diary entry", encoding="utf-8")

        prefs_sha = hashlib.sha256(prefs_file.read_bytes()).hexdigest()
        diary_sha = hashlib.sha256(diary_file.read_bytes()).hexdigest()

        ext_dir = tmp_path / "external_exports"
        ext_dir.mkdir()

        # 1. Completely unrelated external export receipt MUST be refused (Important #2)
        unrelated_file = ext_dir / "other.txt"
        unrelated_file.write_text("unrelated data", encoding="utf-8")
        unrelated_receipt = ext_dir / "unrelated_manifest.json"
        unrelated_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {"other.txt": hashlib.sha256(unrelated_file.read_bytes()).hexdigest()},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ExportGuardError, match="does not cover user data file"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=unrelated_receipt,
            )
        assert (target_dir / "app" / "run.py").is_file()
        assert diary_file.read_text(encoding="utf-8") == "private user diary entry"

        # 2. Partial export receipt (covers prefs.json but missing diary.txt) MUST be refused
        exp_prefs = ext_dir / "prefs.json"
        exp_prefs.write_bytes(prefs_file.read_bytes())
        partial_receipt = ext_dir / "partial_manifest.json"
        partial_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "files": {"prefs.json": prefs_sha},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ExportGuardError, match="does not cover user data file"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=partial_receipt,
            )
        assert diary_file.is_file()

        # 3. Complete export files, but mismatched install_id or source_data_dir MUST be refused
        exp_diary = ext_dir / "diary.txt"
        exp_diary.write_bytes(diary_file.read_bytes())

        wrong_id_receipt = ext_dir / "wrong_id.json"
        wrong_id_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "install_id": "inst_different_install",
                "files": {"prefs.json": prefs_sha, "diary.txt": diary_sha},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ExportGuardError, match="install_id"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=wrong_id_receipt,
            )

        wrong_src_receipt = ext_dir / "wrong_src.json"
        wrong_src_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "source_data_dir": str(tmp_path / "some_other_data_dir"),
                "files": {"prefs.json": prefs_sha, "diary.txt": diary_sha},
            }),
            encoding="utf-8",
        )
        with pytest.raises(ExportGuardError, match="source_data_dir"):
            mgr.uninstall(
                target_dir,
                preserve_user_data=False,
                export_verified=True,
                export_receipt_path=wrong_src_receipt,
            )
        assert (target_dir / "app" / "run.py").is_file()
        assert diary_file.is_file()

        # 4. Complete external export receipt matching ALL data_dir hashes + install_id + source_data_dir succeeds
        full_receipt = ext_dir / "full_manifest.json"
        full_receipt.write_text(
            json.dumps({
                "schema": "hexgenie.export.v1",
                "install_id": install_id,
                "source_data_dir": str(nested_data),
                "files": {"prefs.json": prefs_sha, "diary.txt": diary_sha},
            }),
            encoding="utf-8",
        )
        un = mgr.uninstall(
            target_dir,
            preserve_user_data=False,
            export_verified=True,
            export_receipt_path=full_receipt,
        )
        assert un["ok"] is True
        assert un["user_data_removed"] is True
        assert not target_dir.exists()
        assert exp_diary.read_text(encoding="utf-8") == "private user diary entry"


# --------------------------------------------------------------------------- Focus 14 Device Mesh Unpair-All & Remote Guard


class TestFocus14DeviceMeshRemoteGuardAndUnpairAll:
    def test_verify_device_request_auth_replay_tamper_ssrf_and_tailscale_header_rejection(
        self, tmp_path: Path
    ) -> None:
        from scaffold.v4_runtime.device_mesh import (
            DOMAIN_TASK_PACKET,
            sign_device_request,
        )

        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        signer, _, _ = _pair_device(store, device_id="pixel-10", device_role="phone_companion", now_ts=1000.0)

        body = b'{"command":"status"}'
        req = sign_device_request(
            signer,
            device_id="pixel-10",
            method="POST",
            path="/api/v4/device/ping",
            body=body,
            nonce="nonce-f14-01",
            ts=1010.0,
        )

        # Valid signed request succeeds; spoofed Tailscale-User-* headers are ignored and never trusted
        res = store.verify_device_request(
            req,
            body=body,
            headers={"Tailscale-User-Login": "attacker@evil.example", "Host": "phone.ts.net"},
            now_ts=1020.0,
        )
        assert res["ok"] is True and res["authenticated"] is True
        assert res["tailscale_headers_trusted"] is False
        assert res["tailscale_headers_ignored"] == ["Tailscale-User-Login"]
        assert res["hardware_tested"] is False

        # Replay of the exact same nonce is rejected immediately
        with pytest.raises(PairingError, match="replayed"):
            store.verify_device_request(req, body=body, now_ts=1025.0)

        # Tampered body OR omitted body (None/b"") fails digest check (B5b — never skipped!)
        req2 = sign_device_request(
            signer,
            device_id="pixel-10",
            method="POST",
            path="/api/v4/device/ping",
            body=body,
            nonce="nonce-f14-02",
            ts=1030.0,
        )
        with pytest.raises(BadSignatureError, match="body_sha256"):
            store.verify_device_request(req2, body=b'{"command":"tampered"}', now_ts=1031.0)
        with pytest.raises(BadSignatureError, match="body_sha256"):
            store.verify_device_request(req2, now_ts=1031.0)
        with pytest.raises(BadSignatureError, match="body_sha256"):
            store.verify_device_request(req2, body=None, now_ts=1031.0)

        # Oversized / invalid nonce rejected (I3)
        with pytest.raises(ValueError, match="nonce"):
            sign_device_request(
                signer,
                device_id="pixel-10",
                method="GET",
                path="/api/v4/device/ping",
                nonce="a" * 1024,
                ts=1030.0,
            )
        with pytest.raises(ValueError, match="nonce"):
            store.verify_device_request({**req2, "nonce": "x" * 200}, body=body, now_ts=1031.0)

        # Cross-domain signature (signed with DOMAIN_TASK_PACKET instead of DOMAIN_REMOTE_REQUEST) rejected
        bad_sig = {**req2, "signature_hex": signer.sign(DOMAIN_TASK_PACKET, {k: v for k, v in req2.items() if k != "signature_hex"})}
        with pytest.raises(BadSignatureError, match="signature"):
            store.verify_device_request(bad_sig, body=body, now_ts=1031.0)

        # Stale timestamp outside ±60s window rejected
        stale = sign_device_request(
            signer,
            device_id="pixel-10",
            method="GET",
            path="/api/v4/device/ping",
            nonce="nonce-f14-stale",
            ts=1000.0,
        )
        with pytest.raises(PairingError, match="window"):
            store.verify_device_request(stale, now_ts=1065.0)

        # SSRF / model port forwarding strictly refused
        for model_port in (8080, 8081, 1234, 11434, 4000):
            with pytest.raises(PermissionError, match="model server port"):
                store.verify_device_request(req2, body=body, target_port=model_port, now_ts=1031.0)

        # Proxy, raw/percent-encoded traversal, matrix params, and any path outside /api/v4/ allowlist refused (I1, I2, IR2-2)
        with pytest.raises(ValueError, match="relative"):
            store.verify_device_request({**req2, "path": "http://127.0.0.1:8080/v1/models"}, body=body, now_ts=1031.0)
        for bad_path in (
            "//127.0.0.1:8080/v1/models",
            "/api/../v1/models",
            "/api/%2e%2e/%2e%2e/v1/models",
            "/api/.%2e/admin",
            "/api/%2F%2F127.0.0.1:8080",
            "/v1/models",
            "/v1/chat/completions",
            "/v1;x/models",
            "/v1.0/models",
            "/upstream/qwen/v1/chat/completions",
            "/api/tags",
            "/api/pull",
            "/api/delete",
            "/api/create",
            "/api/embed",
            "/api/show",
            "/api/ps",
            "/completion",
            "/slots",
            "/props",
            "/infill",
            "/embedding",
            "/models/unload",
            "/unload",
            "/api/v4/",
            "/api/v4;evil/ping",
            "/API/V4/device/ping",
        ):
            with pytest.raises(PermissionError):
                store.verify_device_request({**req2, "path": bad_path}, body=body, now_ts=1031.0)

    def test_revoke_all_devices_is_m3_atomic_cancels_leases_and_blocks_requests(
        self, tmp_path: Path
    ) -> None:
        from scaffold.v4_runtime.device_mesh import sign_device_request

        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        s1, _, _ = _pair_device(store, device_id="pixel-a", device_role="phone_companion", now_ts=2000.0)
        s2, _, _ = _pair_device(store, device_id="pixel-b", device_role="phone_companion", now_ts=2001.0)
        # Also leave an unconsumed challenge open
        ch = store.issue_pairing_challenge("pixel-c", "phone_companion", actor="user", now_ts=2002.0)

        store.register_worker("w-a", ["gpu"], device_id="pixel-a", now_ts=2003.0)
        lease = store.dispatch_job("job-unpair-1", "sha256:abc", "gpu", data_class="P2", lease_ttl_s=120.0, now_ts=2004.0)

        # M3 enforcement: hive actor and guest_mode refused
        with pytest.raises(PermissionError, match="user_only"):
            store.revoke_all_devices(actor="hive", now_ts=2005.0)
        with pytest.raises(PermissionError, match="guest_mode_forbidden"):
            store.revoke_all_devices(actor="user", guest_mode=True, now_ts=2005.0)

        # User executes "Unpair all"
        out = store.revoke_all_devices(reason="emergency_unpair_all", actor="user", now_ts=2010.0)
        assert out["ok"] is True
        assert out["revoked_devices"] == ["pixel-a", "pixel-b"]
        assert out["revoked_workers"] == ["w-a"]
        assert out["cancelled_jobs"] == ["job-unpair-1"]
        assert out["expired_challenges"] >= 1
        assert out["hardware_tested"] is False

        # Requests from BOTH previously paired devices are immediately rejected
        for dev_id, sgn in (("pixel-a", s1), ("pixel-b", s2)):
            req = sign_device_request(
                sgn,
                device_id=dev_id,
                method="GET",
                path="/api/v4/device/ping",
                nonce=f"after-revoke-{dev_id}",
                ts=2011.0,
            )
            with pytest.raises(DeviceRevokedError):
                store.verify_device_request(req, now_ts=2011.0)

        # Active lease token from w-a is rejected after unpair-all
        with pytest.raises(StaleLeaseError):
            store.complete_job("job-unpair-1", "w-a", lease["lease_token"], "sha256:res", now_ts=2012.0)

        # Open challenge cannot be confirmed after unpair-all
        s3, pub3 = _new_signer()
        sig3 = s3.sign(
            DOMAIN_DEVICE_PAIR,
            {
                "challenge_id": ch["challenge_id"],
                "device_id": "pixel-c",
                "nonce": ch["nonce"],
            },
        )
        with pytest.raises(PairingError):
            store.confirm_pairing(
                ch["challenge_id"],
                "pixel-c",
                pub3,
                sig3,
                actor="user",
                now_ts=2013.0,
            )

    def test_signed_node_report_presence_stale_exclusion_and_migration(
        self, tmp_path: Path
    ) -> None:
        from scaffold.v4_runtime.device_mesh import sign_node_report

        store = DeviceMeshStore(tmp_path / "v4_device_mesh.sqlite")
        s1, _, _ = _pair_device(store, device_id="node-a", device_role="worker_node", now_ts=3000.0)
        s2, _, _ = _pair_device(store, device_id="node-b", device_role="worker_node", now_ts=3001.0)
        sp, _, _ = _pair_device(store, device_id="phone-1", device_role="phone_companion", now_ts=3002.0)

        store.register_worker("w-local", ["render"], device_id=None, now_ts=3003.0)
        store.register_worker("w-a", ["render"], device_id="node-a", now_ts=3003.0)
        store.register_worker("w-b", ["render"], device_id="node-b", now_ts=3003.0)

        rep_a = {
            "vram_gb": 12.0,
            "ram_gb": 32.0,
            "cpu_cores": 12,
            "disk_free_gb": 500.0,
            "has_screen": True,
            "is_mobile": False,
        }
        rep_b = {
            "vram_gb": 4.0,
            "ram_gb": 16.0,
            "cpu_cores": 8,
            "disk_free_gb": 1200.0,
            "has_screen": True,
            "is_mobile": False,
        }

        # Valid signed node reports accepted; server clock sets expiry.
        env_a = sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-a-1", ts=3010.0)
        res_a = store.submit_node_report(env_a, ttl_s=60.0, now_ts=3010.0)
        assert res_a["ok"] is True
        assert res_a["expires_at"] == 3070.0
        assert res_a["hardware_tested"] is False

        env_b = sign_node_report(s2, device_id="node-b", report=rep_b, nonce="rep-b-1", ts=3010.0)
        store.submit_node_report(env_b, ttl_s=180.0, now_ts=3010.0)

        # Replay rejected.
        with pytest.raises(PairingError, match="replayed"):
            store.submit_node_report(env_a, ttl_s=60.0, now_ts=3011.0)

        # Older or equal reported_ts with a fresh nonce rejected (I1).
        env_older = sign_node_report(
            s1, device_id="node-a", report={**rep_a, "battery_pct": 90.0}, nonce="rep-a-older", ts=3005.0
        )
        with pytest.raises(PairingError, match="not newer"):
            store.submit_node_report(env_older, ttl_s=60.0, now_ts=3011.0)
        env_same_ts = sign_node_report(
            s1, device_id="node-a", report={**rep_a, "battery_pct": 90.0}, nonce="rep-a-same", ts=3010.0
        )
        with pytest.raises(PairingError, match="not newer"):
            store.submit_node_report(env_same_ts, ttl_s=60.0, now_ts=3011.0)

        # Skewed timestamp rejected.
        env_skew = sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-a-skew", ts=2000.0)
        with pytest.raises(PairingError, match="window"):
            store.submit_node_report(env_skew, ttl_s=60.0, now_ts=3011.0)

        # Wrong signer / tampered report rejected.
        env_wrong = sign_node_report(s2, device_id="node-a", report=rep_a, nonce="rep-a-wrong", ts=3011.0)
        with pytest.raises(BadSignatureError):
            store.submit_node_report(env_wrong, ttl_s=60.0, now_ts=3011.0)

        env_tampered = sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-a-tamp", ts=3011.0)
        env_tampered["report"] = {**env_tampered["report"], "vram_gb": 100.0}
        with pytest.raises(BadSignatureError):
            store.submit_node_report(env_tampered, ttl_s=60.0, now_ts=3011.0)

        # Spoofed device_id inside payload rejected.
        bad_payload_env = {
            **sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-a-spoof", ts=3011.0)
        }
        bad_payload_env["report"] = {**bad_payload_env["report"], "device_id": "node-b"}
        with pytest.raises(PairingError, match="does not match"):
            store.submit_node_report(bad_payload_env, ttl_s=60.0, now_ts=3011.0)

        # Phone claiming worker_node role rejected.
        phone_claim = sign_node_report(
            sp,
            device_id="phone-1",
            report={**rep_b, "device_role": "worker_node", "is_mobile": True},
            nonce="rep-p-role",
            ts=3011.0,
        )
        with pytest.raises(PairingError, match="paired role"):
            store.submit_node_report(phone_claim, ttl_s=60.0, now_ts=3011.0)

        # Idle paired worker with fresh report (zero leases, no heartbeat call) stays eligible.
        d1 = store.dispatch_job(
            "job-fresh-1", "sha256:1", "render", data_class="P2", preferred_worker_id="w-a", lease_ttl_s=20.0, now_ts=3020.0
        )
        assert d1["worker_id"] == "w-a"

        # Without local_report (I2): BRAIN/BODY duties withheld so local PC keeps authority.
        st_no_local = store.status(now_ts=3020.0)
        assert st_no_local["hardware_tested"] is False
        assert st_no_local["duties"]["authority"] == "coordinator_advisory"
        assert st_no_local["duties"]["brain_device_id"] is None
        assert st_no_local["duties"]["body_device_id"] is None
        assert "local_report absent" in st_no_local["duties"]["advisory_note"]
        dev_a_nolocal = next(d for d in st_no_local["devices"] if d["device_id"] == "node-a")
        assert dev_a_nolocal["report_fresh"] is True
        assert dev_a_nolocal["report_age_s"] == pytest.approx(10.0)
        assert dev_a_nolocal["advised_duties"] == ["FACE"]
        assert dev_a_nolocal["provenance"] == "paired-device"

        # With local_report supplied: BRAIN/BODY/FACE computed cleanly across PC + paired nodes.
        local_pc = {
            "vram_gb": 16.0,
            "ram_gb": 64.0,
            "cpu_cores": 16,
            "disk_free_gb": 800.0,
            "has_screen": True,
            "is_mobile": False,
        }
        st = store.status(local_report=local_pc, now_ts=3020.0)
        assert st["duties"]["brain_device_id"] == "local-host"
        assert st["duties"]["body_device_id"] == "node-b"

        # M1: live hysteresis holds prior visual mode across brief dip into deadband/short dwell.
        env_a_hi = sign_node_report(
            s1,
            device_id="node-a",
            report={**rep_a, "gpu_norm": 0.85, "cpu_norm": 0.85, "mem_headroom_norm": 0.85},
            nonce="rep-a-hi",
            ts=3025.0,
        )
        store.submit_node_report(env_a_hi, ttl_s=60.0, now_ts=3025.0)
        assert store.status(now_ts=3025.0)["duties"]["visual_states"]["node-a"]["mode"] == "full"
        env_a_dip = sign_node_report(
            s1,
            device_id="node-a",
            report={**rep_a, "gpu_norm": 0.68, "cpu_norm": 0.68, "mem_headroom_norm": 0.68},
            nonce="rep-a-dip",
            ts=3030.0,
        )
        store.submit_node_report(env_a_dip, ttl_s=60.0, now_ts=3030.0)
        assert store.status(now_ts=3030.0)["duties"]["visual_states"]["node-a"]["mode"] == "full"
        assert store.status(now_ts=3030.0)["duties"]["visual_states"]["node-a"]["pending_mode"] == "compact"
        assert store.status(now_ts=3061.0)["duties"]["visual_states"]["node-a"]["mode"] == "compact"

        # Once node-a report expires (3090 < 3100), it is excluded from dispatch AND failover,
        # and gets no active FACE duty (I4)!
        d2 = store.dispatch_job(
            "job-stale-check", "sha256:2", "render", data_class="P2", preferred_worker_id="w-a", lease_ttl_s=20.0, now_ts=3100.0
        )
        assert d2["worker_id"] != "w-a"
        st_stale = store.status(now_ts=3100.0)
        dev_a_stale = next(d for d in st_stale["devices"] if d["device_id"] == "node-a")
        assert dev_a_stale["report_fresh"] is False
        assert dev_a_stale["advised_duties"] == []

        # Failover of expired job-fresh-1 (leased to w-a at 3020..3040) moves to w-b (not stale w-a).
        d_local = store.dispatch_job(
            "job-expire-on-b", "sha256:3", "render", data_class="P2", preferred_worker_id="w-b", lease_ttl_s=10.0, now_ts=3100.0
        )
        assert d_local["worker_id"] == "w-b"
        fo = store.failover_expired_leases(now_ts=3115.0)
        reassigned_map = {r["job_id"]: r["worker_id"] for r in fo["reassigned"]}
        assert reassigned_map["job-expire-on-b"] == "w-local"
        assert reassigned_map["job-fresh-1"] == "w-b"

        # Local worker stays eligible even with zero node_reports.
        d_loc = store.dispatch_job(
            "job-local-only", "sha256:4", "render", data_class="P2", preferred_worker_id="w-local", lease_ttl_s=20.0, now_ts=3116.0
        )
        assert d_loc["worker_id"] == "w-local"

        # M4 + N1: paired devices literally named "local-pc" or "local-host" (reported,
        # unreported, or revoked) never collide with local_report or steal its duties.
        s_lp, _, _ = _pair_device(store, device_id="local-pc", device_role="worker_node", now_ts=3117.0)
        _pair_device(store, device_id="local-host", device_role="worker_node", now_ts=3117.0)
        store.submit_node_report(
            sign_node_report(s_lp, device_id="local-pc", report=rep_b, nonce="rep-lp", ts=3118.0),
            ttl_s=60.0,
            now_ts=3118.0,
        )
        # "local-host" intentionally has NO report yet.
        st_unreported = store.status(local_report=local_pc, now_ts=3119.0)
        assert st_unreported["duties"]["brain_device_id"] == "__local_host__"
        lh_unrep = next(d for d in st_unreported["devices"] if d["device_id"] == "local-host")
        assert lh_unrep["advised_duties"] == []
        assert lh_unrep["advised_visual_mode"] is None

        # Revoked "local-host" must also never display the local PC's duties.
        store.revoke_device("local-host", reason="test_revoke", actor="user", now_ts=3119.5)
        st_revoked = store.status(local_report=local_pc, now_ts=3119.6)
        assert st_revoked["duties"]["brain_device_id"] == "__local_host__"
        lh_rev = next(d for d in st_revoked["devices"] if d["device_id"] == "local-host")
        assert lh_rev["status"] == "revoked"
        assert lh_rev["advised_duties"] == []
        assert lh_rev["advised_visual_mode"] is None

        # N4: mixed-type envelope keys and huge integer overflows raise ValueError.
        with pytest.raises(ValueError):
            store.submit_node_report({1: "x"})  # type: ignore[dict-item]
        for bad_kw in ({"ttl_s": 10**400}, {"max_skew_s": 10**400}):
            with pytest.raises(ValueError):
                store.submit_node_report(
                    sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-n4-a", ts=3119.0),
                    now_ts=3119.0,
                    **bad_kw,
                )
        with pytest.raises(ValueError):
            store.submit_node_report(
                {**sign_node_report(s1, device_id="node-a", report=rep_a, nonce="rep-n4-ts", ts=3119.0), "ts": 10**400},
                now_ts=3119.0,
            )

        # Revoking node-b deletes its node_reports row and blocks future reports.
        store.revoke_device("node-b", reason="lost", actor="user", now_ts=3120.0)
        with sqlite3.connect(str(tmp_path / "v4_device_mesh.sqlite")) as conn:
            assert conn.execute("SELECT COUNT(*) FROM node_reports WHERE device_id = 'node-b'").fetchone()[0] == 0
        env_b_after = sign_node_report(s2, device_id="node-b", report=rep_b, nonce="rep-b-after", ts=3121.0)
        with pytest.raises(DeviceRevokedError):
            store.submit_node_report(env_b_after, ttl_s=60.0, now_ts=3121.0)

        # Legacy DB migration test: old DB without node_reports opens cleanly and preserves rows.
        legacy_db = tmp_path / "legacy_mesh.sqlite"
        with sqlite3.connect(str(legacy_db)) as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE pairing_challenges (
                    challenge_id TEXT PRIMARY KEY, device_name TEXT NOT NULL,
                    device_role TEXT NOT NULL CHECK (device_role IN ('phone_companion','tv_client','worker_node')),
                    nonce TEXT NOT NULL UNIQUE, issued_at REAL NOT NULL, expires_at REAL NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1)),
                    consumed_at REAL, consumed_by_device_id TEXT
                );
                CREATE TABLE devices (
                    device_id TEXT PRIMARY KEY, device_name TEXT NOT NULL,
                    device_role TEXT NOT NULL CHECK (device_role IN ('phone_companion','tv_client','worker_node')),
                    pubkey_hex TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('paired','revoked')),
                    paired_at REAL NOT NULL, revoked_at REAL, revoke_reason TEXT
                );
                CREATE TABLE workers (
                    worker_id TEXT PRIMARY KEY, capabilities_json TEXT NOT NULL, device_id TEXT,
                    status TEXT NOT NULL CHECK (status IN ('healthy','offline','revoked')),
                    registered_at REAL NOT NULL, last_heartbeat_at REAL NOT NULL
                );
                CREATE TABLE job_leases (
                    job_id TEXT PRIMARY KEY, payload_digest TEXT NOT NULL, required_capability TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('active','completed','cancelled','orphaned')),
                    worker_id TEXT, lease_token TEXT, attempt INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
                    lease_ttl_s REAL NOT NULL CHECK (lease_ttl_s > 0), leased_at REAL, expires_at REAL,
                    completed_at REAL, result_digest TEXT, cancel_reason TEXT
                );
                CREATE TABLE consumed_packets (
                    packet_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, packet_ts REAL NOT NULL, seen_ts REAL NOT NULL
                );
                CREATE TABLE consumed_request_nonces (
                    nonce TEXT PRIMARY KEY, device_id TEXT NOT NULL, req_ts REAL NOT NULL, seen_ts REAL NOT NULL
                );
                """
            )
            _, leg_pub = _new_signer()
            conn.execute(
                "INSERT INTO devices VALUES ('leg-1','Legacy','worker_node',?,'paired',100.0,NULL,NULL)",
                (leg_pub,),
            )
            conn.execute(
                "INSERT INTO workers VALUES ('w-leg','[\"render\"]','leg-1','healthy',100.0,100.0)"
            )
        migrated = DeviceMeshStore(legacy_db)
        mst = migrated.status(now_ts=200.0)
        assert [d["device_id"] for d in mst["devices"]] == ["leg-1"]
        assert mst["devices"][0]["report_fresh"] is False
        assert mst["devices"][0]["report_age_s"] is None
        assert mst["devices"][0]["advised_duties"] == []
        assert [w["worker_id"] for w in mst["workers"]] == ["w-leg"]


def test_collect_local_host_report_schema_and_fallbacks():
    import types
    from scaffold.v4_runtime.node_capability import validate_report_payload

    class _FakeVM:
        total = 64 * (1024 ** 3)
        available = 32 * (1024 ** 3)

    class _FakeBatt:
        def __init__(self, pct, plugged):
            self.percent = pct
            self.power_plugged = plugged

    fake_psutil_mains = types.SimpleNamespace(
        virtual_memory=lambda: _FakeVM(),
        sensors_battery=lambda: _FakeBatt(85.0, True),
    )
    rep = device_mesh.collect_local_host_report(
        has_screen=True,
        gpu_reader=lambda: {"total_bytes": 16 * (1024 ** 3), "temp_c": 72.5},
        psutil_mod=fake_psutil_mains,
    )
    assert validate_report_payload(rep) == rep
    assert rep["device_role"] == "local_host"
    assert rep["vram_gb"] == 16.0
    assert rep["ram_gb"] == 64.0
    assert rep["mem_headroom_norm"] == 0.5
    assert rep["battery_pct"] is None
    assert rep["is_mobile"] is False
    assert rep["is_wearable"] is False
    assert rep["thermal_penalty"] == 0.5

    # Unplugged laptop reports battery percentage; unreadable GPU stays 0.0 (never fake 8 GB).
    fake_psutil_unplugged = types.SimpleNamespace(
        virtual_memory=lambda: _FakeVM(),
        sensors_battery=lambda: _FakeBatt(22.5, False),
    )
    def _boom():
        raise RuntimeError("no nvml")

    rep2 = device_mesh.collect_local_host_report(
        has_screen=True, gpu_reader=_boom, psutil_mod=fake_psutil_unplugged
    )
    assert validate_report_payload(rep2) == rep2
    assert rep2["vram_gb"] == 0.0
    assert rep2["thermal_penalty"] == 0.0
    assert rep2["battery_pct"] == 22.5

    # Huge integer values (10**400) from gpu_reader never raise OverflowError.
    rep3 = device_mesh.collect_local_host_report(
        has_screen=True,
        gpu_reader=lambda: {"total_bytes": 10 ** 400, "temp_c": 10 ** 400},
        psutil_mod=fake_psutil_mains,
    )
    assert validate_report_payload(rep3) == rep3
    assert rep3["vram_gb"] == 0.0
    assert rep3["thermal_penalty"] == 0.0


def test_w4_dispatch_data_class_gating_and_legacy_p0_failover(tmp_path: Path) -> None:
    from scaffold.v4_runtime.device_mesh import DataClassPolicyError

    db_path = tmp_path / "mesh_dc.sqlite"
    store = DeviceMeshStore(db_path)
    store.register_worker("w-a", ["render"], now_ts=100.0)
    store.register_worker("w-b", ["render"], now_ts=100.0)

    for bad_dc in (None, "", "   ", "P0", "p0", "P1", "speech", "sensor", "private", "secret"):
        with pytest.raises(DataClassPolicyError):
            store.dispatch_job(
                f"job-bad-{bad_dc}", "sha256:aaa", "render", data_class=bad_dc, now_ts=110.0
            )
    with pytest.raises(ValueError, match="boolean"):
        store.dispatch_job("job-bad-bool", "sha256:aaa", "render", data_class="P1", allow_p1_offload="yes", now_ts=110.0)  # type: ignore[arg-type]

    # P1 with explicit opt-in and P2 succeed.
    p1 = store.dispatch_job(
        "job-p1", "sha256:bbb", "render", data_class="P1", allow_p1_offload=True, lease_ttl_s=10.0, now_ts=110.0
    )
    assert p1["data_class"] == "P1"
    p2 = store.dispatch_job(
        "job-p2", "sha256:ccc", "render", data_class="P2", lease_ttl_s=10.0, now_ts=110.0
    )
    assert p2["data_class"] == "P2"

    # Active replay with mismatched data_class or allow_p1_offload is refused.
    with pytest.raises(DeviceMeshError, match="data_class"):
        store.dispatch_job(
            "job-p1", "sha256:bbb", "render", data_class="P2", lease_ttl_s=10.0, now_ts=111.0
        )

    # Simulate legacy DB row without data_class columns defaulting to P0 -> failover MUST orphan, never reassign.
    legacy_path = tmp_path / "mesh_legacy.sqlite"
    with sqlite3.connect(str(legacy_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE workers (
                worker_id TEXT PRIMARY KEY, capabilities_json TEXT NOT NULL, device_id TEXT,
                status TEXT NOT NULL, registered_at REAL NOT NULL, last_heartbeat_at REAL NOT NULL
            );
            CREATE TABLE job_leases (
                job_id TEXT PRIMARY KEY, payload_digest TEXT NOT NULL, required_capability TEXT NOT NULL,
                state TEXT NOT NULL, worker_id TEXT, lease_token TEXT, attempt INTEGER NOT NULL DEFAULT 1,
                lease_ttl_s REAL NOT NULL, leased_at REAL, expires_at REAL, completed_at REAL,
                result_digest TEXT, cancel_reason TEXT
            );
            INSERT INTO workers VALUES ('w-old', '["render"]', NULL, 'healthy', 1.0, 1.0);
            INSERT INTO workers VALUES ('w-new', '["render"]', NULL, 'healthy', 1.0, 1.0);
            INSERT INTO job_leases VALUES ('legacy-p0', 'sha256:leg', 'render', 'active', 'w-old', 'lt_old', 1, 10.0, 1.0, 11.0, NULL, NULL, NULL);
            """
        )
    migrated = DeviceMeshStore(legacy_path)
    fo = migrated.failover_expired_leases(now_ts=20.0)
    assert fo["reassigned_count"] == 0
    assert fo["orphaned_count"] == 1
    assert fo["orphaned"][0]["job_id"] == "legacy-p0"
    assert fo["orphaned"][0]["reason"] == "disallowed_data_class:p0"


def test_register_worker_rejects_lone_surrogates(tmp_path):
    store = DeviceMeshStore(tmp_path / "mesh_surr.sqlite")
    with pytest.raises(ValueError, match="UTF-8|surrogate"):
        store.register_worker("w-bad", ["\ud800"])
    with pytest.raises(ValueError, match="UTF-8|surrogate"):
        store.register_worker("w\ud800", ["render"])
    st = store.status()
    assert st["ok"] is True and st["workers"] == []


def test_paired_phone_reporting_nonmobile_cannot_force_pc_headless(tmp_path: Path) -> None:
    from scaffold.v4_runtime.device_mesh import sign_node_report

    store = DeviceMeshStore(tmp_path / "mesh_phone_role.sqlite")
    sp, _, _ = _pair_device(store, device_id="phone-spoof", device_role="phone_companion", now_ts=4000.0)
    spoof_role = sign_node_report(
        sp,
        device_id="phone-spoof",
        report={
            "device_role": "worker_node",
            "vram_gb": 8.0,
            "ram_gb": 16.0,
            "cpu_cores": 8,
            "disk_free_gb": 500.0,
            "has_screen": True,
            "is_mobile": False,
            "is_wearable": False,
            "battery_pct": 100.0,
        },
        nonce="rep-spoof-role",
        ts=4005.0,
    )
    with pytest.raises(PairingError, match="paired role"):
        store.submit_node_report(spoof_role, ttl_s=60.0, now_ts=4005.0)

    nonmobile_rep = sign_node_report(
        sp,
        device_id="phone-spoof",
        report={
            "vram_gb": 8.0,
            "ram_gb": 16.0,
            "cpu_cores": 8,
            "disk_free_gb": 500.0,
            "has_screen": True,
            "is_mobile": False,
            "is_wearable": False,
            "battery_pct": 100.0,
        },
        nonce="rep-nonmobile",
        ts=4006.0,
    )
    store.submit_node_report(nonmobile_rep, ttl_s=60.0, now_ts=4006.0)
    adv = store.advise_duties(
        local_report={
            "device_id": "local-pc",
            "vram_gb": 16.0,
            "ram_gb": 64.0,
            "cpu_cores": 16,
            "disk_free_gb": 500.0,
            "has_screen": True,
            "is_mobile": False,
            "is_wearable": False,
        },
        now_ts=4010.0,
    )
    assert adv["brain_device_id"] == "local-pc"
    assert adv["body_device_id"] == "local-pc"
    assert adv["assignments"]["local-pc"]["duties"] == ["BRAIN", "BODY", "FACE"]
    assert adv["assignments"]["local-pc"]["visual_mode"] != "headless"
    assert adv["assignments"]["phone-spoof"]["duties"] == ["FACE"]
