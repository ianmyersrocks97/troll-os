"""Focus 12 Lane 2 (W07c, T54): Tests for sanitized website projection publisher."""
from __future__ import annotations

import copy
import getpass
import hashlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from . import pantheon_projection as pp
from . import projection_publisher as pub

SHA_A = "a" * 64
SHA_B = "b" * 64
SHA_C = "c" * 64
MANIFEST_A = "implementation/focus12-ev-publication.json"
MANIFEST_B = "implementation/focus12-fail-publication.json"
MANIFEST_C = "implementation/focus12-gap-publication.json"

EVIDENCE_INDEX = {
    MANIFEST_A: SHA_A,
    MANIFEST_B: SHA_B,
    MANIFEST_C: SHA_C,
}

EV_A = [{"note_id": "NOTE-A", "manifest": MANIFEST_A, "sha256": SHA_A}]
EV_B = [{"note_id": "NOTE-B", "manifest": MANIFEST_B, "sha256": SHA_B}]
EV_C = [{"note_id": "NOTE-C", "manifest": MANIFEST_C, "sha256": SHA_C}]


def _override(field: str, value: str, *, ev=EV_A, scope="profile.cpu offline", as_of="2026-12-19", **extra):
    return {field: value, "scope": scope, "as_of": as_of, "evidence": copy.deepcopy(ev), **extra}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_junction_or_symlink(link: Path, target: Path) -> bool:
    if sys.platform == "win32":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if r.returncode == 0:
            return True
    try:
        os.symlink(target, link, target_is_directory=target.is_dir())
        return True
    except OSError:
        return False


# -- headers, pack lint, offline guarantee -------------------------------------------------------
def test_module_headers_and_pack_lint_clean():
    assert pub.HANDSFREE_LEVEL == "H0"
    assert pub.DATA_CLASS_MAX == "P2"
    here = Path(pub.__file__).resolve()
    lint = pp.lint_pack_strings([here])
    assert lint["ok"] is True, lint["violations"]


def test_strictly_offline_zero_network(tmp_path, monkeypatch):
    def _deny(*_a, **_kw):
        raise AssertionError("network must never be contacted by projection_publisher")

    monkeypatch.setattr(socket.socket, "connect", _deny)
    monkeypatch.setattr(socket, "create_connection", _deny)

    stage_dir = tmp_path / "offline_stage"
    res = pub.stage_publication_bundle(stage_dir, release_id="focus12-offline", as_of="2026-12-19")
    assert res["ok"] is True
    v = pub.verify_staged_bundle(stage_dir, "focus12-offline")
    assert v["ok"] is True and v["errors"] == [] and v["verified_files"] == 3


# -- build_publication_bundle --------------------------------------------------------------------
def test_build_publication_bundle_seed_defaults_and_determinism():
    b1 = pub.build_publication_bundle(as_of="2026-12-19")
    b2 = pub.build_publication_bundle(as_of="2026-12-19")
    assert b1["bundle_sha256"] == b2["bundle_sha256"]
    assert b1["manifest_sha256"] == b2["manifest_sha256"]
    assert b1["release_id"] == "focus12-dev"
    assert b1["as_of"] == "2026-12-19"
    assert b1["manifest_path"] == "implementation/focus12-dev-publication.json"

    # CURRENT_PROJECTION.json
    proj = b1["projection"]
    assert proj["schema"] == "hive-public-projection-v1"
    assert pp.validate_projection(proj) == {"ok": True, "errors": []}

    # CURRENT_STATUS.json
    st = b1["status"]
    assert st["schema_version"] == 1
    assert st["as_of"] == "2026-12-19"
    assert st["release_id"] == "focus12-dev"
    assert st["projection_path"] == "hive/CURRENT_PROJECTION.json"
    proj_bytes = b1["files"]["hive/CURRENT_PROJECTION.json"].encode("utf-8")
    assert st["projection_sha256"] == hashlib.sha256(proj_bytes).hexdigest()
    sc = st["summary_counts"]
    assert sc["total_rows"] == 70
    assert sc["unknown_rows"] == 70
    assert sc["evidenced_rows"] == 0
    assert sc["failure_rows"] == 0

    # CURRENT_RELEASE.json
    rel = b1["release"]
    assert rel == {
        "schema": "hive-public-release-v1",
        "release_id": "focus12-dev",
        "source_head": None,
        "level_a_status": "verified_offline",
        "level_b_status": "deferred",
        "as_of": "2026-12-19",
    }

    # Publication manifest lists all 3 exported JSON files with exact sizes & digests
    manifest = b1["publication"]
    assert manifest["schema"] == "hive-public-publication-v1"
    assert manifest["bundle_sha256"] == b1["bundle_sha256"]
    listed = {f["path"]: f for f in manifest["files"]}
    assert set(listed) == {
        "hive/CURRENT_PROJECTION.json",
        "hive/CURRENT_STATUS.json",
        "hive/CURRENT_RELEASE.json",
    }
    for rel_path, entry in listed.items():
        raw = b1["files"][rel_path].encode("utf-8")
        assert b"\r\n" not in raw
        assert entry["bytes"] == len(raw)
        assert entry["sha256"] == hashlib.sha256(raw).hexdigest()


def test_build_bundle_with_evidenced_passes_and_preserved_failures():
    overrides = {
        "hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=EV_A, verifier="v1", tested=5, held_out=2),
        "hive:cap:C03": _override("readiness", "REJECTED", ev=EV_B, verifier="v1", tested=3, held_out=1),
        "hive:sys:SYS01": _override("readiness", "INCONCLUSIVE", ev=EV_B),
        "hive:rcp:RCP01": _override("readiness", "REVOKED", ev=EV_B),
        "hive:ms:MS1": _override("state", "BLOCKED", ev=EV_B),
        "hive:gap:N01": _override("disposition", "blocked", ev=EV_C),
        "hive:gap:N02": _override("disposition", "implemented_verified", ev=EV_C),
        "profile.cpu": {
            "edition_panels": {
                "edition.butler": _override("state", "SMOKE_PASSED", ev=EV_A),
                "edition.pantheon": _override("state", "REJECTED", ev=EV_B),
            }
        },
        "hive:rtx:RT-X01": _override("state", "BLOCKED", ev=EV_B),
    }
    bundle = pub.build_publication_bundle(
        status_overrides=overrides,
        evidence_index=EVIDENCE_INDEX,
        source_head="abcdef1234567",
        release_id="focus12-rc1",
        as_of="2026-12-19",
    )
    assert bundle["release"]["source_head"] == "abcdef1234567"
    assert bundle["projection"]["generated_by"] == "v4_governance.pantheon_projection"

    sc = bundle["status"]["summary_counts"]
    assert sc["total_rows"] == 70
    assert sc["evidenced_rows"] == 10
    assert sc["unknown_rows"] == 60
    # REJECTED (C03), INCONCLUSIVE (SYS01), REVOKED (RCP01), BLOCKED (MS1),
    # blocked (N01), REJECTED (profile.cpu/pantheon), BLOCKED (RT-X01) => 7 failure rows preserved
    assert sc["failure_rows"] == 7

    # Verify every failure row is still present verbatim in CURRENT_PROJECTION.json
    st = bundle["projection"]["status"]
    cap_map = {r["id"]: r for r in st["capabilities"]}
    assert cap_map["hive:cap:C03"]["readiness"] == "REJECTED"
    assert cap_map["hive:cap:C02"]["readiness"] == "SMOKE_PASSED"
    assert cap_map["hive:cap:C01"]["readiness"] == "UNKNOWN"
    gap_map = {r["id"]: r for r in st["gaps"]}
    assert gap_map["hive:gap:N01"]["disposition"] == "blocked"


# -- Spec v4 §10.4 export rules (all 7 rules fail-closed) ----------------------------------------
@pytest.mark.parametrize(
    "leak",
    [
        "C:\\Users\\ian\\secret.txt",
        "D:\\hive-work\\unified-v3\\notes",
        "D:/hive-work/private.json",
        "/home/alice/data",
        "/Users/bob/Desktop",
        "/root/.ssh/id_rsa",
        "~/private",
        "holdout/case-01.json",
        "held-out-label=1",
        "evaluator_store/run.db",
        "evaluator/scores.json",
        "api_key=12345",
        "my secret token",
        "password=hunter2",
        "credential leak",
        "Bearer abcdefgh12345678",
        "-----BEGIN PRIVATE KEY-----",
        "private_key_blob",
        "sk-abcdefgh12345678",
        "ghp_abcdefgh12345678",
        "AKIAIOSFODNN7EXAMPLE",
        "nvapi-abcdefgh12345678",
    ],
)
def test_rule2_private_leaks_raise_sanitization_error(leak):
    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", scope=leak)},
        )


def test_rule2_private_leak_in_release_id_refused():
    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(release_id="holdout-rel1", as_of="2026-12-19")
    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(release_id="evaluator-rel1", as_of="2026-12-19")


def test_rule1_hand_edited_extra_top_level_key_refused():
    bundle = pub.build_publication_bundle(as_of="2026-12-19")
    tampered = copy.deepcopy(bundle["projection"])
    tampered["hand_edited_banner"] = "looks great"
    res = pub.validate_projection_export_rules(tampered)
    assert res["ok"] is False
    assert any("unknown/hand-edited top-level keys" in e for e in res["errors"])

    tampered2 = copy.deepcopy(bundle["projection"])
    tampered2["generated_by"] = "manual"
    res2 = pub.validate_projection_export_rules(tampered2)
    assert res2["ok"] is False
    assert any("generated_by" in e for e in res2["errors"])


@pytest.mark.parametrize("bad_val", [0, "0", "pass", "PASS", False])
def test_rule3_unrun_rows_never_zero_or_pass(bad_val):
    bundle = pub.build_publication_bundle(as_of="2026-12-19")
    tampered = copy.deepcopy(bundle["projection"])
    tampered["status"]["capabilities"][0]["readiness"] = bad_val
    res = pub.validate_projection_export_rules(tampered)
    assert res["ok"] is False


def test_rule4_non_unknown_requires_valid_evidence_scope_and_as_of():
    # Missing evidence
    with pytest.raises(pub.PublicationValidationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=[])},
        )
    # Bad sha256 (not 64 hex)
    with pytest.raises(pub.PublicationValidationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index={MANIFEST_A: "not-hex"},
            status_overrides={
                "hive:cap:C02": _override(
                    "readiness",
                    "SMOKE_PASSED",
                    ev=[{"note_id": "N1", "manifest": MANIFEST_A, "sha256": "not-hex"}],
                )
            },
        )
    # Unresolved manifest in evidence_index
    with pytest.raises(pub.PublicationValidationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index={},
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED")},
        )
    # Missing scope
    with pytest.raises(pub.PublicationValidationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", scope="")},
        )
    # Invalid as_of date
    with pytest.raises(pub.PublicationValidationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", as_of="19-12-2026")},
        )


def test_rule5_pack_names_in_registry_refused():
    bundle = pub.build_publication_bundle(as_of="2026-12-19")
    tampered = copy.deepcopy(bundle["projection"])
    tampered["registry"]["positions"][0]["plain_name"] = "Zeus"
    res = pub.validate_projection_export_rules(tampered)
    assert res["ok"] is False
    assert any("pack string" in e for e in res["errors"])


def test_rule6_stripping_failures_or_rows_refused():
    bundle = pub.build_publication_bundle(
        as_of="2026-12-19",
        evidence_index=EVIDENCE_INDEX,
        status_overrides={
            "hive:cap:C03": _override("readiness", "REJECTED", ev=EV_B),
            "hive:ms:MS1": _override("state", "BLOCKED", ev=EV_B),
            "hive:gap:N01": _override("disposition", "blocked", ev=EV_C),
            "hive:rtx:RT-X01": _override("state", "REVOKED", ev=EV_B),
        },
    )
    for section in ("capabilities", "milestones", "gaps", "device_roles"):
        tampered = copy.deepcopy(bundle["projection"])
        tampered["status"][section].pop(0)
        res = pub.validate_projection_export_rules(tampered)
        assert res["ok"] is False
        assert any("preserve_failures" in e for e in res["errors"])

    # Also test stripping an edition panel from a profile
    tampered_prof = copy.deepcopy(bundle["projection"])
    tampered_prof["status"]["profiles"][0]["edition_panels"].pop()
    res_prof = pub.validate_projection_export_rules(tampered_prof)
    assert res_prof["ok"] is False
    assert any("preserve_failures" in e for e in res_prof["errors"])

    # Explicit preserve_failures check catches a downgraded failure override
    downgraded = copy.deepcopy(bundle["projection"])
    for row in downgraded["status"]["capabilities"]:
        if row["id"] == "hive:cap:C03":
            row.update(readiness="UNKNOWN", scope=None, as_of=None, evidence=[])
    res_down = pub.validate_projection_export_rules(
        downgraded,
        status_overrides={"hive:cap:C03": _override("readiness", "REJECTED", ev=EV_B)},
    )
    assert res_down["ok"] is False
    assert any("preserve_failures" in e and "hive:cap:C03" in e for e in res_down["errors"])


# -- stage_publication_bundle & verify_staged_bundle ---------------------------------------------
def test_stage_and_verify_round_trip_and_restage(tmp_path):
    stage_dir = tmp_path / "staging"
    overrides = {
        "hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=EV_A),
        "hive:cap:C04": _override("readiness", "BLOCKED", ev=EV_B),
    }
    staged = pub.stage_publication_bundle(
        stage_dir,
        status_overrides=overrides,
        evidence_index=EVIDENCE_INDEX,
        source_head="1234567abcdef",
        release_id="focus12-stage1",
        as_of="2026-12-19",
    )
    assert staged["ok"] is True
    assert Path(staged["staged_dir"]) == stage_dir.resolve()
    assert len(staged["files"]) == 4
    expected_paths = {
        "hive/CURRENT_PROJECTION.json",
        "hive/CURRENT_STATUS.json",
        "hive/CURRENT_RELEASE.json",
        "implementation/focus12-stage1-publication.json",
    }
    assert {f["path"] for f in staged["files"]} == expected_paths
    for rel in expected_paths:
        assert (stage_dir / rel).is_file()
    # Zero leftover temp files
    assert not list(stage_dir.rglob(".tmp-pub-*"))

    # Independent reload & verification
    verified = pub.verify_staged_bundle(stage_dir, "focus12-stage1", evidence_index=EVIDENCE_INDEX)
    assert verified["ok"] is True
    assert verified["errors"] == []
    assert verified["verified_files"] == 3
    assert verified["manifest_sha256"] == staged["manifest_sha256"]

    # Re-staging with updated release_id succeeds atomically
    staged2 = pub.stage_publication_bundle(
        stage_dir,
        release_id="focus12-stage2",
        as_of="2026-12-20",
    )
    assert staged2["ok"] is True
    v2 = pub.verify_staged_bundle(stage_dir, "focus12-stage2")
    assert v2["ok"] is True and v2["verified_files"] == 3


def test_verify_detects_tampering_and_digest_mismatch(tmp_path):
    stage_dir = tmp_path / "tamper_stage"
    pub.stage_publication_bundle(stage_dir, release_id="focus12-t1", as_of="2026-12-19")

    # 1. Tamper with CURRENT_RELEASE.json bytes -> digest mismatch
    rel_file = stage_dir / "hive" / "CURRENT_RELEASE.json"
    orig_rel = rel_file.read_bytes()
    rel_doc = json.loads(orig_rel.decode("utf-8"))
    rel_doc["level_b_status"] = "verified"
    rel_file.write_text(json.dumps(rel_doc, indent=2) + "\n", encoding="utf-8")
    res = pub.verify_staged_bundle(stage_dir, "focus12-t1")
    assert res["ok"] is False
    assert any("sha256 mismatch" in e for e in res["errors"])
    rel_file.write_bytes(orig_rel)

    # 2. Tamper with CURRENT_PROJECTION.json AND update manifest digest -> still caught by export rules
    proj_file = stage_dir / "hive" / "CURRENT_PROJECTION.json"
    manifest_file = stage_dir / "implementation" / "focus12-t1-publication.json"
    status_file = stage_dir / "hive" / "CURRENT_STATUS.json"
    proj_doc = json.loads(proj_file.read_text(encoding="utf-8"))
    proj_doc["hand_edited"] = True
    new_proj_bytes = (json.dumps(proj_doc, indent=2) + "\n").encode("utf-8")
    proj_file.write_bytes(new_proj_bytes)
    new_proj_sha = hashlib.sha256(new_proj_bytes).hexdigest()

    st_doc = json.loads(status_file.read_text(encoding="utf-8"))
    st_doc["projection_sha256"] = new_proj_sha
    new_st_bytes = (json.dumps(st_doc, indent=2) + "\n").encode("utf-8")
    status_file.write_bytes(new_st_bytes)
    new_st_sha = hashlib.sha256(new_st_bytes).hexdigest()

    m_doc = json.loads(manifest_file.read_text(encoding="utf-8"))
    for entry in m_doc["files"]:
        if entry["path"] == "hive/CURRENT_PROJECTION.json":
            entry["bytes"] = len(new_proj_bytes)
            entry["sha256"] = new_proj_sha
        elif entry["path"] == "hive/CURRENT_STATUS.json":
            entry["bytes"] = len(new_st_bytes)
            entry["sha256"] = new_st_sha
    m_doc["bundle_sha256"] = pub._compute_bundle_sha256(m_doc["files"])
    manifest_file.write_text(json.dumps(m_doc, indent=2) + "\n", encoding="utf-8")

    res2 = pub.verify_staged_bundle(stage_dir, "focus12-t1")
    assert res2["ok"] is False
    assert any("unknown/hand-edited top-level keys" in e for e in res2["errors"])


def test_verify_detects_private_leak_injected_on_disk(tmp_path):
    stage_dir = tmp_path / "leak_stage"
    pub.stage_publication_bundle(stage_dir, release_id="focus12-leak", as_of="2026-12-19")

    rel_file = stage_dir / "hive" / "CURRENT_RELEASE.json"
    rel_doc = json.loads(rel_file.read_text(encoding="utf-8"))
    rel_doc["level_b_status"] = "D:\\hive-work\\secret"
    rel_file.write_text(json.dumps(rel_doc, indent=2) + "\n", encoding="utf-8")

    res = pub.verify_staged_bundle(stage_dir, "focus12-leak")
    assert res["ok"] is False
    assert any("windows drive path" in e or "secret" in e for e in res["errors"])


# -- containment, traversal, protected paths, symlinks/junctions ---------------------------------
@pytest.mark.parametrize(
    "bad_dir",
    [
        "",
        "   ",
        "../escape",
        "foo/../../bar",
        "C:\\Windows\\System32\\hive_pub",
        "C:\\",
        "D:\\",
        "\\\\server\\share\\stage",
        "//server/share/stage",
        "\\\\.\\PhysicalDrive0",
        "D:\\sites\\mominc.online\\public",
        "D:\\Mom Inc\\site",
        "D:\\repos\\mom-postiz\\out",
        "D:\\repo\\.git\\pub",
        "D:\\stage\x00evil",
    ],
)
def test_containment_refuses_protected_and_traversal_staging_dirs(bad_dir):
    with pytest.raises(pub.PublicationContainmentError):
        pub.stage_publication_bundle(bad_dir, as_of="2026-12-19")
    res = pub.verify_staged_bundle(bad_dir, "focus12-dev")
    assert res["ok"] is False and res["verified_files"] == 0


@pytest.mark.parametrize("bad_rid", ["", "../evil", "a/b", "a\\b", "bad id", "rel\x001", ".."])
def test_containment_refuses_unsafe_release_ids(tmp_path, bad_rid):
    with pytest.raises(pub.PublicationContainmentError):
        pub.stage_publication_bundle(tmp_path / "ok", release_id=bad_rid, as_of="2026-12-19")
    res = pub.verify_staged_bundle(tmp_path / "ok", bad_rid)
    assert res["ok"] is False


def test_containment_refuses_symlink_or_junction_staging_dir_and_subdir(tmp_path):
    real_target = tmp_path / "real_outside"
    real_target.mkdir()
    link_dir = tmp_path / "link_stage"
    if not _make_junction_or_symlink(link_dir, real_target):
        pytest.skip("cannot create symlink or junction in this environment")

    with pytest.raises(pub.PublicationContainmentError, match="symlink/junction"):
        pub.stage_publication_bundle(link_dir, as_of="2026-12-19")
    assert list(real_target.iterdir()) == []

    # Also refuse a junction planted as the `hive/` subdirectory inside an otherwise clean staging_dir
    clean_stage = tmp_path / "clean_stage"
    clean_stage.mkdir()
    hive_link = clean_stage / "hive"
    if not _make_junction_or_symlink(hive_link, real_target):
        pytest.skip("cannot create subdir symlink/junction in this environment")
    with pytest.raises(pub.PublicationContainmentError, match="symlink/junction"):
        pub.stage_publication_bundle(clean_stage, as_of="2026-12-19")
    assert list(real_target.iterdir()) == []


def test_cli_stage_and_verify_round_trip(tmp_path, capsys):
    stage_dir = tmp_path / "cli_stage"
    rc1 = pub.main([
        "stage",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cli",
        "--as-of", "2026-12-19",
    ])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["ok"] is True

    rc2 = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cli",
    ])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["ok"] is True and out2["verified_files"] == 3

    rc_bad = pub.main([
        "stage",
        "--staging-dir", "D:\\sites\\mominc.online\\out",
        "--release-id", "focus12-cli",
    ])
    assert rc_bad == 2


# -- Focus 12 Remediation Lane 2 regressions (Opus Rev 1: 1 Blocking + 3 Important) --------------
def _opus_leak_probes() -> list[str]:
    probes = [
        "//fileserver/share/hive",
        "/mnt/c/hive-work/x",
        "/opt/hive/a",
        "/tmp/hive/b",
        "/var/log/hive",
        "/srv/hive/data",
        "/etc/passwd",
        "file:///d/hive-work",
        "%USERPROFILE%/hive",
        "$HOME/hive",
        "${USERPROFILE}/hive",
        "D\uff1a/secret",
        "D\uff1a/hive-work/notes",
        "\u2215Users\u2215me",
        "D\uff1a\u29f5private",
        "hold\u200bout",
        "eval\u200buator",
        "token=abc123",
        "auth_token: xyz987",
    ]
    user = getpass.getuser()
    if user and len(user) >= 3:
        probes.append(f"user {user} ran it")
        probes.append(f"user {user[0]}\u200b{user[1:]} ran it")
    host = socket.gethostname()
    if host and len(host) >= 3:
        probes.append(f"ran on {host}")
    return probes


@pytest.mark.parametrize("leak", _opus_leak_probes())
def test_remediation_opus_private_leak_probes_blocked(leak):
    assert pub.scan_private_text(leak, where="$probe"), f"scan_private_text missed {leak!r}"
    assert pub.scan_private_data({"scope": leak}, where="$probe"), f"scan_private_data missed {leak!r}"
    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", scope=leak)},
        )


def test_remediation_local_username_word_boundary_and_uri_schemes_blocked(monkeypatch):
    monkeypatch.setattr(getpass, "getuser", lambda: "bobcat")
    monkeypatch.setenv("USERNAME", "bobcat")
    # Word-bounded username matches standalone token, not unrelated superstring
    assert pub.scan_private_text("user bobcat ran it")
    assert not pub.scan_private_text("mybobcatbox offline profile")
    assert not pub.scan_private_text("Model/component discovery and acquisition")
    # All :// URI schemes (including http:// and https://) are refused in public export bundles
    assert pub.scan_private_text("https://example.org/docs")
    assert pub.scan_private_text("http://internal.local/status")


def test_remediation_verify_rejects_stray_unmanifested_files_and_planted_links(tmp_path):
    stage_dir = tmp_path / "stray_stage"
    pub.stage_publication_bundle(stage_dir, release_id="focus12-stray", as_of="2026-12-19")
    assert pub.verify_staged_bundle(stage_dir, "focus12-stray")["ok"] is True

    # Drop a stray file inside hive/
    stray = stage_dir / "hive" / "SECRET_private.json"
    stray.write_text('{"oops": true}\n', encoding="utf-8")
    res = pub.verify_staged_bundle(stage_dir, "focus12-stray")
    assert res["ok"] is False
    assert any("stray unmanifested files" in e and "hive/SECRET_private.json" in e for e in res["errors"])
    stray.unlink()

    # Drop a stray file at staging_root
    stray_root = stage_dir / "README.txt"
    stray_root.write_text("extra\n", encoding="utf-8")
    res_root = pub.verify_staged_bundle(stage_dir, "focus12-stray")
    assert res_root["ok"] is False
    assert any("stray unmanifested files" in e and "README.txt" in e for e in res_root["errors"])
    stray_root.unlink()

    # Plant a symlink/junction directory inside staging_root
    outside = tmp_path / "outside_target"
    outside.mkdir()
    (outside / "leak.txt").write_text("do not traverse", encoding="utf-8")
    planted_link = stage_dir / "extra_link"
    if _make_junction_or_symlink(planted_link, outside):
        res_link = pub.verify_staged_bundle(stage_dir, "focus12-stray")
        assert res_link["ok"] is False
        assert any("symlink/junction" in e for e in res_link["errors"])


@pytest.mark.parametrize(
    "protected_dir",
    [
        "D:\\MBS Pages\\public",
        "D:\\mbs-pages\\out",
        "D:\\mominc\\out",
        "D:\\hive-work\\unified-v3\\stage",
        "D:\\hive-ai\\stage",
        "C:\\Windows\\Temp\\hive_pub",
        "C:\\Program Files\\hive_pub",
        "C:\\ProgramData\\hive_pub",
    ],
)
def test_remediation_protected_live_sites_and_system_paths_refused(protected_dir):
    assert pub.is_protected_path(protected_dir) is True
    with pytest.raises(pub.PublicationContainmentError):
        pub.stage_publication_bundle(protected_dir, as_of="2026-12-19")


def test_remediation_refuses_staging_inside_git_repo_and_worktree(tmp_path):
    # 1. Directory with .git directory (standard repo)
    repo = tmp_path / "sample_repo"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(pub.PublicationContainmentError, match="git repository/worktree"):
        pub.stage_publication_bundle(repo / "nested" / "stage_out", as_of="2026-12-19")

    # 2. Directory with .git file (git worktree)
    worktree = tmp_path / "sample_worktree"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: ../sample_repo/.git/worktrees/wt1\n", encoding="utf-8")
    with pytest.raises(pub.PublicationContainmentError, match="git repository/worktree"):
        pub.stage_publication_bundle(worktree / "out", as_of="2026-12-19")

    # 3. Current unified-v3 repo ancestor itself is refused
    repo_root = Path(__file__).resolve().parents[2]
    with pytest.raises(pub.PublicationContainmentError):
        pub.stage_publication_bundle(repo_root / "tmp_stage_forbidden", as_of="2026-12-19")


def test_remediation_verify_bundle_sha256_and_status_overrides_anchors(tmp_path):
    stage_dir = tmp_path / "anchor_stage"
    overrides = {
        "hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=EV_A),
        "hive:cap:C03": _override("readiness", "REJECTED", ev=EV_B),
    }
    staged = pub.stage_publication_bundle(
        stage_dir,
        status_overrides=overrides,
        evidence_index=EVIDENCE_INDEX,
        release_id="focus12-anchor",
        as_of="2026-12-19",
    )
    bundle_sha = staged["bundle_sha256"]

    # Exact digest + overrides + evidence_index succeeds
    ok_res = pub.verify_staged_bundle(
        stage_dir,
        "focus12-anchor",
        evidence_index=EVIDENCE_INDEX,
        status_overrides=overrides,
        expected_bundle_sha256=bundle_sha,
    )
    assert ok_res["ok"] is True

    # Mismatched expected_bundle_sha256 fails
    bad_sha_res = pub.verify_staged_bundle(
        stage_dir,
        "focus12-anchor",
        evidence_index=EVIDENCE_INDEX,
        expected_bundle_sha256="0" * 64,
    )
    assert bad_sha_res["ok"] is False
    assert any("expected_bundle_sha256 mismatch" in e for e in bad_sha_res["errors"])

    # Malformed expected_bundle_sha256 fails
    malformed_sha_res = pub.verify_staged_bundle(
        stage_dir,
        "focus12-anchor",
        expected_bundle_sha256="not-a-sha",
    )
    assert malformed_sha_res["ok"] is False

    # Re-stage a clean seed bundle (silently resetting REJECTED C03 to UNKNOWN):
    # Passing status_overrides to verify_staged_bundle catches the silently dropped failure!
    stage_dir_reset = tmp_path / "reset_stage"
    pub.stage_publication_bundle(stage_dir_reset, release_id="focus12-anchor", as_of="2026-12-19")
    caught_reset = pub.verify_staged_bundle(
        stage_dir_reset,
        "focus12-anchor",
        status_overrides=overrides,
    )
    assert caught_reset["ok"] is False
    assert any("preserve_failures" in e and "hive:cap:C03" in e for e in caught_reset["errors"])


def test_remediation_cli_verify_evidence_index_and_expected_bundle_sha256(tmp_path, capsys):
    stage_dir = tmp_path / "cli_anchor_stage"
    overrides = {
        "hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=EV_A),
    }
    staged = pub.stage_publication_bundle(
        stage_dir,
        status_overrides=overrides,
        evidence_index=EVIDENCE_INDEX,
        release_id="focus12-cliverify",
        as_of="2026-12-19",
    )
    ev_good = tmp_path / "evidence_good.json"
    ev_good.write_text(json.dumps(EVIDENCE_INDEX), encoding="utf-8")
    ev_empty = tmp_path / "evidence_empty.json"
    ev_empty.write_text(json.dumps({}), encoding="utf-8")

    # 1. Both --evidence-index and --expected-bundle-sha256 match -> rc 0
    rc_ok = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cliverify",
        "--evidence-index", str(ev_good),
        "--expected-bundle-sha256", staged["bundle_sha256"],
    ])
    assert rc_ok == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    # 2. Unresolved --evidence-index -> rc 1
    rc_bad_ev = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cliverify",
        "--evidence-index", str(ev_empty),
    ])
    assert rc_bad_ev == 1
    out_bad_ev = json.loads(capsys.readouterr().out)
    assert out_bad_ev["ok"] is False
    assert any("does not resolve in the evidence index" in e for e in out_bad_ev["errors"])

    # 3. Wrong --expected-bundle-sha256 -> rc 1
    rc_bad_sha = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cliverify",
        "--evidence-index", str(ev_good),
        "--expected-bundle-sha256", "f" * 64,
    ])
    assert rc_bad_sha == 1
    out_bad_sha = json.loads(capsys.readouterr().out)
    assert out_bad_sha["ok"] is False
    assert any("expected_bundle_sha256 mismatch" in e for e in out_bad_sha["errors"])

    # 4. Missing --evidence-index file -> rc 2
    rc_missing = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-cliverify",
        "--evidence-index", str(tmp_path / "does_not_exist.json"),
    ])
    assert rc_missing == 2
    capsys.readouterr()


# -- Focus 12 Round-3 Micro-Remediation Lane A (Opus Rev 1 r2: B1 + N1 + N4) ---------------------
_OPUS_R2_LEAK_PROBES = [
    # MSYS / Git-Bash / Cygwin drive paths
    "/d/hive-work/unified-v3",
    "/c/hive-work/x",
    "/cygdrive/c/x",
    # Network / file URI schemes
    "smb://fileserver/share/hive",
    "nfs://",
    "nfs://fileserver/export",
    "ftp://",
    "ftp://files.local/data",
    "sftp://",
    "sftp://host/path",
    "webdav://",
    "webdav://host/share",
    # Expanded Unix root paths
    "/usr/bin/env",
    "/proc/self/environ",
    "/dev/shm",
    "/run/user/1000",
    "/media/x",
    "/Volumes/x",
    "/private/var/x",
    "/nix/store/x",
    "/snap/x",
    "/data/x",
    "/workspace/x",
    # Broad secret key-value assignments
    "client_secret=x",
    "access_token=x",
    "refresh_token=x",
    "session_token: x",
    "id_token=x",
    "api key = x",
    "pwd=x",
    "AWS_SECRET_ACCESS_KEY=x",
    # Common secret token prefixes
    "eyJhbGciOiJIUzI1NiJ9.abc",
    "glpat-12345678",
    "hf_abcdef123456",
    "AIzaSyDummy12345",
    "sk_live_abcdef1234",
    "sk_test_abcdef1234",
    # Invisible / zero-width / variation-selector / combining / Hangul-filler / Braille-blank chars
    "hold\u034fout",
    "hold\u115fout",
    "hold\u1160out",
    "hold\u3164out",
    "hold\u2800out",
    "hold\ufe0fout",
    "eval\u3164uator",
    "D\u034f:/hive-work/x",
    # Lookalike colons and slashes (including combining solidus \u0338)
    "D\u2236/hive-work/x",
    "D\u02d0/hive-work/x",
    "D\u0589/hive-work/x",
    "D:\u2571hive-work/x",
    "D:\u0338hive-work/x",
    "\u2571etc\u2571passwd",
    "\u0338usr\u0338bin\u0338env",
]


@pytest.mark.parametrize("probe", _OPUS_R2_LEAK_PROBES)
def test_r2_b1_opus_leak_probes_blocked_globally(probe):
    assert pub.scan_private_text(probe, where="$r2"), f"scan_private_text missed {probe!r}"
    assert pub.scan_private_data({"scope": probe}, where="$r2"), f"scan_private_data missed {probe!r}"
    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", scope=probe)},
        )


@pytest.mark.parametrize(
    "field_kind,bad_val",
    [
        ("scope", "custom/relative/path"),
        ("scope", "non-ascii-caf\u00e9"),
        ("scope", "key=value"),
        ("scope", "drive:relative"),
        ("note_id", "NOTE/A"),
        ("note_id", "NOTE\u200bA"),
        ("note_id", "NOTE=1"),
        ("verifier", "exact/v1"),
        ("verifier", "ver\u00e91"),
        ("verifier", "v1=ok"),
    ],
)
def test_r2_b1_metadata_strict_printable_ascii_charset(field_kind, bad_val):
    if field_kind == "scope":
        ov = {"hive:cap:C02": _override("readiness", "SMOKE_PASSED", scope=bad_val)}
    elif field_kind == "note_id":
        bad_ev = [{"note_id": bad_val, "manifest": MANIFEST_A, "sha256": SHA_A}]
        ov = {"hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=bad_ev)}
    else:
        ov = {"hive:cap:C02": _override("readiness", "SMOKE_PASSED", verifier=bad_val)}

    with pytest.raises(pub.PublicationSanitizationError):
        pub.build_publication_bundle(
            as_of="2026-12-19",
            evidence_index=EVIDENCE_INDEX,
            status_overrides=ov,
        )

    # Also verify validate_projection_export_rules directly refuses tampered metadata fields
    base = pub.build_publication_bundle(
        as_of="2026-12-19",
        evidence_index=EVIDENCE_INDEX,
        status_overrides={"hive:cap:C02": _override("readiness", "SMOKE_PASSED", verifier="exact@v1")},
    )["projection"]
    tampered = copy.deepcopy(base)
    c02 = next(r for r in tampered["status"]["capabilities"] if r["id"] == "hive:cap:C02")
    if field_kind == "scope":
        c02["scope"] = bad_val
    elif field_kind == "note_id":
        c02["evidence"][0]["note_id"] = bad_val
    else:
        c02["verifier"] = bad_val
    res = pub.validate_projection_export_rules(tampered, evidence_index=EVIDENCE_INDEX)
    assert res["ok"] is False
    assert any("metadata charset" in e for e in res["errors"])


def test_r2_n4_verify_rejects_hardlinked_manifested_files_and_ads(tmp_path):
    stage_dir = tmp_path / "hardlink_stage"
    pub.stage_publication_bundle(stage_dir, release_id="focus12-hl", as_of="2026-12-19")
    assert pub.verify_staged_bundle(stage_dir, "focus12-hl")["ok"] is True

    # 1. Hardlink a manifested data file (hive/CURRENT_RELEASE.json) -> st_nlink == 2 -> refused
    rel_file = stage_dir / "hive" / "CURRENT_RELEASE.json"
    outside_link = tmp_path / "outside_hardlink_release.json"
    os.link(rel_file, outside_link)
    try:
        assert os.lstat(rel_file).st_nlink > 1
        res = pub.verify_staged_bundle(stage_dir, "focus12-hl")
        assert res["ok"] is False
        assert any("hardlinked" in e and "CURRENT_RELEASE.json" in e for e in res["errors"])
    finally:
        outside_link.unlink()

    assert pub.verify_staged_bundle(stage_dir, "focus12-hl")["ok"] is True

    # 2. Hardlink the publication manifest itself -> st_nlink == 2 -> refused
    manifest_file = stage_dir / "implementation" / "focus12-hl-publication.json"
    outside_m_link = tmp_path / "outside_hardlink_manifest.json"
    os.link(manifest_file, outside_m_link)
    try:
        assert os.lstat(manifest_file).st_nlink > 1
        res_m = pub.verify_staged_bundle(stage_dir, "focus12-hl")
        assert res_m["ok"] is False
        assert any("hardlinked" in e and "focus12-hl-publication.json" in e for e in res_m["errors"])
    finally:
        outside_m_link.unlink()

    # 3. ADS / colon relative paths are refused by _safe_child_path and manifest verification
    with pytest.raises(pub.PublicationContainmentError, match="ADS|colon"):
        pub._safe_child_path(stage_dir.resolve(), "hive/CURRENT_RELEASE.json:hidden")

    m_doc = json.loads(manifest_file.read_text(encoding="utf-8"))
    m_doc["files"].append({
        "path": "hive/CURRENT_RELEASE.json:hidden",
        "bytes": 0,
        "sha256": "0" * 64,
    })
    manifest_file.write_text(json.dumps(m_doc, indent=2) + "\n", encoding="utf-8")
    res_ads = pub.verify_staged_bundle(stage_dir, "focus12-hl")
    assert res_ads["ok"] is False
    assert any("ADS" in e or "colon" in e for e in res_ads["errors"])


def test_r2_n1_verify_anchored_flag_and_cli_status_overrides(tmp_path, capsys):
    stage_dir = tmp_path / "n1_stage"
    overrides = {
        "hive:cap:C02": _override("readiness", "SMOKE_PASSED", ev=EV_A),
        "hive:cap:C03": _override("readiness", "REJECTED", ev=EV_B),
    }
    staged = pub.stage_publication_bundle(
        stage_dir,
        status_overrides=overrides,
        evidence_index=EVIDENCE_INDEX,
        release_id="focus12-n1",
        as_of="2026-12-19",
    )

    # Unanchored verify -> anchored=False
    v_unanchored = pub.verify_staged_bundle(stage_dir, "focus12-n1", evidence_index=EVIDENCE_INDEX)
    assert v_unanchored["ok"] is True
    assert v_unanchored["anchored"] is False

    # Anchored verify (matching) -> anchored=True, ok=True
    v_anchored = pub.verify_staged_bundle(
        stage_dir,
        "focus12-n1",
        evidence_index=EVIDENCE_INDEX,
        expected_bundle_sha256=staged["bundle_sha256"],
    )
    assert v_anchored["ok"] is True
    assert v_anchored["anchored"] is True

    # Anchored verify (mismatched) -> anchored=True, ok=False
    v_mismatch = pub.verify_staged_bundle(
        stage_dir,
        "focus12-n1",
        expected_bundle_sha256="0" * 64,
    )
    assert v_mismatch["ok"] is False
    assert v_mismatch["anchored"] is True

    # Early-return error still carries accurate anchored flag
    v_missing_unanchored = pub.verify_staged_bundle(tmp_path / "no_such_dir", "focus12-n1")
    assert v_missing_unanchored["ok"] is False and v_missing_unanchored["anchored"] is False
    v_missing_anchored = pub.verify_staged_bundle(
        tmp_path / "no_such_dir",
        "focus12-n1",
        expected_bundle_sha256=staged["bundle_sha256"],
    )
    assert v_missing_anchored["ok"] is False and v_missing_anchored["anchored"] is True

    # CLI verify --status-overrides
    ev_file = tmp_path / "ev.json"
    ev_file.write_text(json.dumps(EVIDENCE_INDEX), encoding="utf-8")
    ov_file = tmp_path / "overrides.json"
    ov_file.write_text(json.dumps(overrides), encoding="utf-8")

    rc_ok = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-n1",
        "--evidence-index", str(ev_file),
        "--status-overrides", str(ov_file),
        "--expected-bundle-sha256", staged["bundle_sha256"],
    ])
    assert rc_ok == 0
    out_ok = json.loads(capsys.readouterr().out)
    assert out_ok["ok"] is True and out_ok["anchored"] is True

    # Silently reset bundle (drops REJECTED C03 back to UNKNOWN) -> caught by CLI --status-overrides
    reset_dir = tmp_path / "n1_reset_stage"
    pub.stage_publication_bundle(reset_dir, release_id="focus12-n1", as_of="2026-12-19")
    rc_drop = pub.main([
        "verify",
        "--staging-dir", str(reset_dir),
        "--release-id", "focus12-n1",
        "--status-overrides", str(ov_file),
    ])
    assert rc_drop == 1
    out_drop = json.loads(capsys.readouterr().out)
    assert out_drop["ok"] is False and out_drop["anchored"] is False
    assert any("preserve_failures" in e and "hive:cap:C03" in e for e in out_drop["errors"])

    # Missing or invalid --status-overrides -> rc 2
    rc_missing = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-n1",
        "--status-overrides", str(tmp_path / "missing_overrides.json"),
    ])
    assert rc_missing == 2
    bad_ov_file = tmp_path / "bad_overrides.json"
    bad_ov_file.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    rc_bad_type = pub.main([
        "verify",
        "--staging-dir", str(stage_dir),
        "--release-id", "focus12-n1",
        "--status-overrides", str(bad_ov_file),
    ])
    assert rc_bad_type == 2
    capsys.readouterr()
