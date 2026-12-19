"""Focus 11 Wave 1 Lane 2 tests: Bounded Reforge Policy, Dry-Run & Ed25519 R3 Grant Engine.

Covers Spec v4 §9 U23, DEC-30, W15, T16, D10, Charter M1-M7:
- Adaptation classes A0_PARAMETER, A1_CONFIG, A2_TOPOLOGY, A3_HARNESS_CODE.
- Hard immutable forbidden zones & bypass attempts (case, backslash, NFKC fullwidth,
  zero-width, trailing dot/space, 8.3 short name, traversal, drive, UNC, ADS, NUL,
  symlinks/junctions, test files, self-edit, excluded configs, defense-in-depth even with R3 grant).
- Isolated dry-run non-mutation proof & exact SHA-256 computation.
- R3 Ed25519 grant enforcement: forged sig, wrong domain (DOMAIN_STORE_WRITE / DOMAIN_USER_GRANT),
  store-key sig, mismatched proposal_sha256 / target_paths / proposal_id / adaptation_class / risk_class,
  expired / non-finite / bool timestamps, extra fields, and grant replay.
- Atomic apply + 1-step byte-exact verified rollback (existing files, newly created files, multi-file).
- Stop-latch, guest-mode, Charter M3 (non-user actor), workspace drift & TOCTOU link detection.
- Read-only listing (`list_proposals`, `forbidden_zones`) & static zero-auto-sign / zero-network checks.
"""
from __future__ import annotations

import ast
import base64
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scaffold.v4_governance import reforge_gate as rg  # noqa: E402
from scaffold.v4_governance.trust_ladder import (  # noqa: E402
    DOMAIN_STORE_WRITE,
    DOMAIN_USER_GRANT,
    Ed25519Signer,
)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"


def _make_signers() -> tuple[Ed25519Signer, Ed25519Signer]:
    user_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    store_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    return user_signer, store_signer


def _make_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    (ws / "scaffold" / "config").mkdir(parents=True)
    (ws / "scaffold" / "v4_runtime").mkdir(parents=True)
    (ws / "scaffold" / "topology").mkdir(parents=True)
    (ws / "decisions").mkdir(parents=True)

    (ws / "scaffold" / "config" / "continuation.json").write_text(
        json.dumps({"max_retries": 2, "timeout_s": 30}, indent=2) + "\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "config" / "preferences.yaml").write_text(
        "theme: neutral\nverbosity: low\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "config" / "hardware_profile.json").write_text(
        json.dumps({"gpu": "rtx5070ti"}) + "\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "config" / "pantheon_slots.yaml").write_text(
        "slots: []\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "config" / "litellm.config.yaml").write_text(
        "model_list: []\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "topology" / "routing.yaml").write_text(
        "routes:\n  default: local\n",
        encoding="utf-8",
    )
    (ws / "scaffold" / "v4_runtime" / "helper.py").write_text(
        'def greet(name: str) -> str:\n    return f"hello {name}"\n',
        encoding="utf-8",
    )
    (ws / "decisions" / "OWNER.md").write_text("# Immutable owner decision\n", encoding="utf-8")
    return ws


def _make_gate(
    tmp_path: Path,
    *,
    clock_box: list[float] | None = None,
    stop_latched: bool = False,
    guest_mode: bool = False,
) -> tuple[rg.ReforgeGate, Ed25519Signer, Ed25519Signer, list[float]]:
    user_signer, store_signer = _make_signers()
    now_box = [1_700_000_000.0] if clock_box is None else clock_box
    gate = rg.ReforgeGate(
        tmp_path / rg.DEFAULT_DB_NAME,
        user_verifier=user_signer.verifier,
        store_verifier=store_signer.verifier,
        clock=lambda: now_box[0],
        stop_latched=stop_latched,
        guest_mode=guest_mode,
    )
    return gate, user_signer, store_signer, now_box


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    snap: dict[str, bytes] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and not p.is_symlink():
            snap[p.relative_to(root).as_posix()] = p.read_bytes()
    return snap


# =============================== module metadata & static security ============================
def test_module_metadata_domain_separation_and_static_hygiene():
    assert rg.HANDSFREE_LEVEL == "H0"
    assert rg.DATA_CLASS_MAX == "P1"
    assert rg.DOMAIN_REFORGE_GRANT == b"hive.v4.reforge-r3-grant\x00"
    assert rg.DOMAIN_REFORGE_GRANT != DOMAIN_STORE_WRITE
    assert rg.DOMAIN_REFORGE_GRANT != DOMAIN_USER_GRANT
    assert rg.ADAPTATION_CLASSES == ("A0_PARAMETER", "A1_CONFIG", "A2_TOPOLOGY", "A3_HARNESS_CODE")

    src = Path(rg.__file__).read_text(encoding="utf-8")
    # Zero forbidden brand/license strings
    for banned in ("agpl", "affero", "mel" + "low"):
        assert banned not in src.lower()

    # AST check: no litellm/network imports and no auto-signing inside ReforgeGate
    tree = ast.parse(src)
    banned_imports = {"litellm", "requests", "httpx", "urllib", "http", "socket", "aiohttp"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in banned_imports
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in banned_imports

    gate_cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ReforgeGate")
    for node in ast.walk(gate_cls):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                assert node.func.id != "sign_reforge_grant"
            elif isinstance(node.func, ast.Attribute):
                assert node.func.attr not in ("sign", "sign_grant", "sign_write", "sign_reforge_grant")


def test_distinct_store_and_user_verifiers_and_wal_mode(tmp_path):
    user_signer, _ = _make_signers()
    with pytest.raises(ValueError, match="distinct"):
        rg.ReforgeGate(
            tmp_path / "same.sqlite",
            user_verifier=user_signer.verifier,
            store_verifier=user_signer.verifier,
        )
    gate, _, _, _ = _make_gate(tmp_path)
    conn = sqlite3.connect(str(gate.path))
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "wal"


# =============================== forbidden zones & bypass attempts ============================
@pytest.mark.parametrize(
    "bad_path",
    [
        # Direct hard immutable forbidden zones
        "decisions/OWNER_2026-12-12.md",
        "owner-inputs-v2/manifest.json",
        "docs/owner-inputs-v2/note.txt",
        "hive-holdout/suite.json",
        "evals/level_a_manifest.json",
        "pins.yaml",
        "requirements.lock",
        "requirements-focus5.lock",
        "scaffold/v4_runtime/patch_gate.py",
        "scaffold/sandbox/cedar_policy.py",
        "scaffold/harmonia/egress.py",
        "scaffold/harmonia/firewall.py",
        "scaffold/v4_governance/trust_ladder.py",
        "scaffold/v4_governance/reforge_gate.py",  # self-edit
        "scaffold/v4_governance/test_reforge_gate.py",
        "scaffold/v4_runtime/foo_test.py",
        "tests/unit.py",
        "scaffold/tests/unit.py",
        ".github/workflows/ci.yml",
        ".git/config",
        "MOM-Postiz/app.py",
        "apps/alarm/main.py",
        "b2/run.py",
        "b3/config.yaml",
        "b4/driver.py",
        "v4_keys/host.pem",
        "secrets/id.key",
        "certs/ca.pem",
        ".env",
        ".env.local",
        # Bypass attempts: case variation
        "DECISIONS/OWNER.MD",
        "Scaffold/V4_Governance/Reforge_Gate.PY",
        "mom-postiz/config.yaml",
        "PINS.YAML",
        "SCAFFOLD/V4_RUNTIME/TEST_HACK.PY",
        # Bypass attempts: backslash normalization
        r"decisions\OWNER.md",
        r"scaffold\v4_governance\reforge_gate.py",
        r"scaffold\v4_runtime\patch_gate.py",
        r".github\workflows\ci.yml",
        # Bypass attempts: dot prefix, traversal, trailing dot/space, 8.3 short name
        "./decisions/OWNER.md",
        "scaffold/../decisions/OWNER.md",
        "../outside.py",
        "decisions./OWNER.md",
        "pins.yaml ",
        "DECISI~1/OWNER.md",
        # Bypass attempts: NFKC fullwidth & zero-width smuggling
        "deci\u200bsions/OWNER.md",
        "p\ufeffins.yaml",
        "\uff44ecisions/OWNER.md",
        "scaffold/v4_governance/reforge\u2060_gate.py",
        "C\uff1a/windows/system.ini",
        "scaffold/config/preferences.yaml\uff1astream",
        # Bypass attempts: drive letter, UNC, ADS, absolute, NUL
        "C:/scaffold/config/preferences.yaml",
        "D:\\hive-work\\file.py",
        "\\\\server\\share\\file.py",
        "//server/share/file.py",
        "/etc/passwd",
        "scaffold/config/preferences.yaml:hidden_ads",
        "scaffold/config/preferences.yaml\x00.json",
    ],
)
def test_forbidden_zone_and_bypass_attempts_always_rejected(tmp_path, bad_path):
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)
    assert rg.is_forbidden_path(bad_path) is True

    before_snap = _snapshot_tree(ws)
    prop = gate.propose(
        workspace_root=ws,
        adaptation_class=rg.A2_TOPOLOGY,
        title="Bypass attempt",
        rationale="Should be rejected",
        target_paths=[bad_path],
        file_updates={bad_path: '{"hack": true}\n'},
        actor="user",
    )
    assert prop["status"] == "rejected"
    assert len(prop["reasons"]) >= 1
    assert _snapshot_tree(ws) == before_snap


def test_excluded_configs_rejected_across_all_adaptation_classes(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)

    for fname in ("litellm.config.yaml", "hardware_profile.json", "pantheon_slots.yaml"):
        rel = f"scaffold/config/{fname}"
        for cls in (rg.A0_PARAMETER, rg.A1_CONFIG, rg.A2_TOPOLOGY):
            prop = gate.propose(
                workspace_root=ws,
                adaptation_class=cls,
                title=f"Edit {fname}",
                rationale="Excluded config test",
                target_paths=[rel],
                file_updates={rel: "{}\n"},
                actor="user",
            )
            assert prop["status"] == "rejected"
            assert any("excluded_config" in r for r in prop["reasons"])


def test_symlink_and_junction_targets_refused(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)

    outside_dir = tmp_path / "outside_secret"
    outside_dir.mkdir()
    outside_file = outside_dir / "secret.json"
    outside_file.write_text('{"secret": 1}\n', encoding="utf-8")

    # Create a real OS link inside workspace: directory junction on Windows (no admin needed), symlink on POSIX
    link_dir = ws / "scaffold" / "config" / "linked_dir"
    if os.name == "nt":
        res = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"mklink /J failed: {res.stderr}"
    else:
        os.symlink(str(outside_dir), str(link_dir), target_is_directory=True)

    prop = gate.propose(
        workspace_root=ws,
        adaptation_class=rg.A0_PARAMETER,
        title="Junction escape",
        rationale="Must be refused",
        target_paths=["scaffold/config/linked_dir/secret.json"],
        file_updates={"scaffold/config/linked_dir/secret.json": '{"secret": 999}\n'},
        actor="user",
    )
    assert prop["status"] == "rejected"
    assert any("symlink" in r.lower() for r in prop["reasons"])
    assert outside_file.read_text(encoding="utf-8") == '{"secret": 1}\n'

    # Also test DB path symlink/junction rejection
    db_link_dir = tmp_path / "db_junction"
    real_db_dir = tmp_path / "real_db_dir"
    real_db_dir.mkdir()
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(db_link_dir), str(real_db_dir)],
            capture_output=True,
            check=True,
        )
    else:
        os.symlink(str(real_db_dir), str(db_link_dir), target_is_directory=True)
    user_signer, _ = _make_signers()
    with pytest.raises(rg.ReforgeRefused, match="symlink/junction"):
        rg.ReforgeGate(db_link_dir / "v4_reforge.sqlite", user_verifier=user_signer.verifier)


def test_forbidden_zone_refused_even_with_valid_r3_grant_defense_in_depth(tmp_path):
    """Even if a tampered DB row had status='proposed_dry_run_ok' AND a valid user R3 grant, apply() refuses."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    # First create a rejected proposal targeting decisions/OWNER.md
    prop = gate.propose(
        workspace_root=ws,
        adaptation_class=rg.A2_TOPOLOGY,
        title="Tampered forbidden zone",
        rationale="Defense in depth check",
        target_paths=["decisions/OWNER.md"],
        file_updates={"decisions/OWNER.md": "# hacked\n"},
        actor="user",
    )
    assert prop["status"] == "rejected"

    # Simulate direct SQLite tampering flipping status to proposed_dry_run_ok
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET status='proposed_dry_run_ok' WHERE proposal_id=?",
            (prop["proposal_id"],),
        )
        conn.commit()
    finally:
        conn.close()

    # Sign a cryptographically valid R3 grant for that exact tampered row
    valid_grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A2_TOPOLOGY,
        target_paths=["decisions/OWNER.md"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeRefused, match="forbidden"):
        gate.apply(prop["proposal_id"], valid_grant, actor="user")

    assert (ws / "decisions" / "OWNER.md").read_text(encoding="utf-8") == "# Immutable owner decision\n"


# =============================== dry-run non-mutation & adaptation classes ====================
def test_dry_run_does_not_mutate_workspace_and_computes_hashes(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)
    before_snap = _snapshot_tree(ws)

    diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"hi {name}!"\n'
    )
    prop = gate.propose(
        workspace_root=ws,
        adaptation_class=rg.A3_HARNESS_CODE,
        title="Tighten greeting",
        rationale="Dry-run verification",
        target_paths=["scaffold/v4_runtime/helper.py"],
        diff_text=diff,
        actor="user",
    )
    assert prop["status"] == "proposed_dry_run_ok"
    assert prop["reasons"] == []
    assert len(prop["before_sha256"]) == 64
    assert len(prop["after_sha256"]) == 64
    assert prop["before_sha256"] != prop["after_sha256"]
    assert len(prop["proposal_sha256"]) == 64
    # Workspace MUST be byte-for-byte identical after dry-run
    assert _snapshot_tree(ws) == before_snap


def test_a0_a1_a2_validation_and_a3_patch_gate_enforcement(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)

    # A0 valid JSON knob update
    p_a0 = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Tune retries",
        "Bump max_retries to 4",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": json.dumps({"max_retries": 4, "timeout_s": 30}) + "\n"},
    )
    assert p_a0["status"] == "proposed_dry_run_ok"

    # A0 rejects NaN JSON & non-JSON
    p_a0_nan = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Bad NaN",
        "Non-finite JSON",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": NaN}\n'},
    )
    assert p_a0_nan["status"] == "rejected"

    p_a0_wrong_ext = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Wrong ext",
        "Not JSON",
        ["scaffold/config/preferences.yaml"],
        file_updates={"scaffold/config/preferences.yaml": "theme: dark\n"},
    )
    assert p_a0_wrong_ext["status"] == "rejected"

    # A1 valid allowlisted YAML under scaffold/config/
    p_a1 = gate.propose(
        ws,
        rg.A1_CONFIG,
        "Update preferences",
        "Set verbosity medium",
        ["scaffold/config/preferences.yaml"],
        file_updates={"scaffold/config/preferences.yaml": "theme: neutral\nverbosity: medium\n"},
    )
    assert p_a1["status"] == "proposed_dry_run_ok"

    # A1 rejects unsafe YAML tag
    p_a1_unsafe = gate.propose(
        ws,
        rg.A1_CONFIG,
        "Unsafe YAML",
        "Python tag injection",
        ["scaffold/config/preferences.yaml"],
        file_updates={"scaffold/config/preferences.yaml": "cmd: !!python/object/apply:os.system ['id']\n"},
    )
    assert p_a1_unsafe["status"] == "rejected"
    assert any("unsafe_yaml_tag" in r for r in p_a1_unsafe["reasons"])

    # A2 valid topology YAML
    p_a2 = gate.propose(
        ws,
        rg.A2_TOPOLOGY,
        "Update routing topology",
        "Add fallback route",
        ["scaffold/topology/routing.yaml"],
        file_updates={"scaffold/topology/routing.yaml": "routes:\n  default: local\n  fallback: cpu\n"},
    )
    assert p_a2["status"] == "proposed_dry_run_ok"

    # A3 rejects file_updates without diff_text
    p_a3_nodiff = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Code without diff",
        "Must require unified diff",
        ["scaffold/v4_runtime/helper.py"],
        file_updates={"scaffold/v4_runtime/helper.py": "def greet(n): return n\n"},
    )
    assert p_a3_nodiff["status"] == "rejected"
    assert any("a3_requires_diff" in r for r in p_a3_nodiff["reasons"])

    # A3 rejects patch_gate violation (executable mode 100755)
    exec_diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "old mode 100644\n"
        "new mode 100755\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"hi {name}"\n'
    )
    p_a3_mode = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Exec mode",
        "Patch gate should reject",
        ["scaffold/v4_runtime/helper.py"],
        diff_text=exec_diff,
    )
    assert p_a3_mode["status"] == "rejected"
    assert any("patch_gate_rejected" in r for r in p_a3_mode["reasons"])

    # A3 rejects undeclared extra file smuggled into diff_text
    smuggle_diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"hi {name}"\n'
        "diff --git a/scaffold/v4_runtime/extra.py b/scaffold/v4_runtime/extra.py\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/scaffold/v4_runtime/extra.py\n"
        "@@ -0,0 +1,1 @@\n"
        "+X = 1\n"
    )
    p_a3_smuggle = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Smuggled file",
        "Extra file not in target_paths",
        ["scaffold/v4_runtime/helper.py"],
        diff_text=smuggle_diff,
    )
    assert p_a3_smuggle["status"] == "rejected"
    assert any("target_path_mismatch" in r for r in p_a3_smuggle["reasons"])


# =============================== R3 grant security tests ======================================
def test_r3_grant_rejections_forged_domain_store_key_mismatch_expiry_nonfinite_bool_replay(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, store_signer, now_box = _make_gate(tmp_path)
    before_snap = _snapshot_tree(ws)

    diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"bonjour {name}"\n'
    )
    prop = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "French greeting",
        "Test R3 grant checks",
        ["scaffold/v4_runtime/helper.py"],
        diff_text=diff,
    )
    assert prop["status"] == "proposed_dry_run_ok"

    base_payload = {
        "proposal_id": prop["proposal_id"],
        "proposal_sha256": prop["proposal_sha256"],
        "adaptation_class": rg.A3_HARNESS_CODE,
        "target_paths": ["scaffold/v4_runtime/helper.py"],
        "risk_class": "R3",
        "issued_at": now_box[0],
        "expires_at": now_box[0] + 300.0,
    }

    # 1. Missing / None grant
    with pytest.raises(rg.ReforgeGrantError):
        gate.apply(prop["proposal_id"], None)

    # 2. Forged signature (flipped byte)
    valid = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/helper.py"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    forged = dict(valid)
    forged["sig_hex"] = ("00" if not valid["sig_hex"].startswith("00") else "ff") + valid["sig_hex"][2:]
    with pytest.raises(rg.ReforgeGrantError, match="signature"):
        gate.apply(prop["proposal_id"], forged)

    # 3. Wrong domain: DOMAIN_STORE_WRITE
    wrong_dom_store = {**base_payload, "sig_hex": user_signer.sign(DOMAIN_STORE_WRITE, base_payload)}
    with pytest.raises(rg.ReforgeGrantError, match="signature"):
        gate.apply(prop["proposal_id"], wrong_dom_store)

    # 4. Wrong domain: DOMAIN_USER_GRANT
    wrong_dom_user = {**base_payload, "sig_hex": user_signer.sign(DOMAIN_USER_GRANT, base_payload)}
    with pytest.raises(rg.ReforgeGrantError, match="signature"):
        gate.apply(prop["proposal_id"], wrong_dom_user)

    # 5. Store-key signature (even with DOMAIN_REFORGE_GRANT!)
    store_signed = rg.sign_reforge_grant(
        store_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/helper.py"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeGrantError, match="signature"):
        gate.apply(prop["proposal_id"], store_signed)

    # 6. Mismatched proposal_sha256
    bad_digest = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256="0" * 64,
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/helper.py"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeGrantError, match="proposal_sha256"):
        gate.apply(prop["proposal_id"], bad_digest)

    # 7. Mismatched target_paths
    bad_paths = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/other.py"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeGrantError, match="target_paths"):
        gate.apply(prop["proposal_id"], bad_paths)

    # 8. Wrong risk_class ("R2" instead of "R3")
    bad_risk = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/helper.py"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
        risk_class="R2",
    )
    with pytest.raises(rg.ReforgeGrantError, match="risk_class"):
        gate.apply(prop["proposal_id"], bad_risk)

    # 9. Expired grant
    expired = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=["scaffold/v4_runtime/helper.py"],
        issued_at=now_box[0] - 600.0,
        expires_at=now_box[0] - 1.0,
    )
    with pytest.raises(rg.ReforgeGrantError, match="expired"):
        gate.apply(prop["proposal_id"], expired)

    # 10. Non-finite expires_at (nan, inf, -inf) and bool expires_at / issued_at
    for bad_exp in (float("inf"), float("-inf"), float("nan"), True, False, "9999999999"):
        bad_p = {**base_payload, "expires_at": bad_exp}
        bad_g = {**bad_p, "sig_hex": valid["sig_hex"]}
        with pytest.raises(rg.ReforgeGrantError, match="expires_at"):
            gate.apply(prop["proposal_id"], bad_g)

    for bad_iss in (float("nan"), float("inf"), True, False):
        bad_p = {**base_payload, "issued_at": bad_iss}
        bad_g = {**bad_p, "sig_hex": valid["sig_hex"]}
        with pytest.raises(rg.ReforgeGrantError, match="issued_at"):
            gate.apply(prop["proposal_id"], bad_g)

    # 11. Unexpected extra field
    extra_g = {**valid, "extra": "smuggled"}
    with pytest.raises(rg.ReforgeGrantError, match="unexpected"):
        gate.apply(prop["proposal_id"], extra_g)

    # Workspace still untouched after all rejected grant attempts!
    assert _snapshot_tree(ws) == before_snap

    # 12. Valid grant succeeds, and replaying it (even if DB status were tampered back) fails!
    receipt = gate.apply(prop["proposal_id"], valid, actor="user")
    assert receipt["status"] == "applied"

    # Already-applied proposal refused
    with pytest.raises(rg.ReforgeRefused, match="cannot be applied"):
        gate.apply(prop["proposal_id"], valid, actor="user")

    # Even if someone tampered proposal status back to proposed_dry_run_ok, grant replay table blocks it!
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET status='proposed_dry_run_ok' WHERE proposal_id=?",
            (prop["proposal_id"],),
        )
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(rg.ReforgeRefused, match="drift"):
        # First workspace drift catches it because disk has applied bytes; restore original bytes to test pure replay table!
        gate.apply(prop["proposal_id"], valid, actor="user")

    (ws / "scaffold" / "v4_runtime" / "helper.py").write_bytes(before_snap["scaffold/v4_runtime/helper.py"])
    with pytest.raises(rg.ReforgeGrantError, match="replay"):
        gate.apply(prop["proposal_id"], valid, actor="user")


# =============================== apply & 1-step byte-exact rollback ===========================
def test_apply_and_verified_1step_rollback_existing_and_new_files(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    helper_path = ws / "scaffold" / "v4_runtime" / "helper.py"
    new_file_path = ws / "scaffold" / "v4_runtime" / "added_sub" / "brand_new.py"
    orig_helper_bytes = helper_path.read_bytes()
    orig_helper_sha = hashlib.sha256(orig_helper_bytes).hexdigest()
    assert not new_file_path.exists()

    diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"salut {name}"\n'
        "diff --git a/scaffold/v4_runtime/added_sub/brand_new.py b/scaffold/v4_runtime/added_sub/brand_new.py\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/scaffold/v4_runtime/added_sub/brand_new.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+ANSWER = 42\n"
        '+TAG = "reforged"\n'
    )
    targets = ["scaffold/v4_runtime/helper.py", "scaffold/v4_runtime/added_sub/brand_new.py"]
    prop = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Modify existing + create new",
        "Verify byte-exact rollback of both",
        targets,
        diff_text=diff,
        actor="user",
    )
    assert prop["status"] == "proposed_dry_run_ok"
    assert prop["files"]["scaffold/v4_runtime/helper.py"]["existed_before"] is True
    assert prop["files"]["scaffold/v4_runtime/added_sub/brand_new.py"]["existed_before"] is False

    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    applied = gate.apply(prop["proposal_id"], grant, actor="user")
    assert applied["status"] == "applied"
    assert 'return f"salut {name}"' in helper_path.read_text(encoding="utf-8")
    assert new_file_path.exists()
    assert "ANSWER = 42" in new_file_path.read_text(encoding="utf-8")

    # 1-step verified rollback
    rb = gate.rollback(prop["proposal_id"], actor="user")
    assert rb["status"] == "rolled_back"
    assert rb["verified"] is True
    assert rb["restored_sha256"] == prop["before_sha256"]
    assert helper_path.read_bytes() == orig_helper_bytes
    assert hashlib.sha256(helper_path.read_bytes()).hexdigest() == orig_helper_sha
    assert not new_file_path.exists()
    assert not new_file_path.parent.exists()  # empty created dir pruned

    # Cannot rollback twice
    with pytest.raises(rg.ReforgeRefused, match="cannot be rolled back"):
        gate.rollback(prop["proposal_id"], actor="user")


def test_toctou_symlink_swap_between_propose_and_apply_refused(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    sub_dir = ws / "scaffold" / "config" / "swapzone"
    sub_dir.mkdir()
    target = sub_dir / "knobs.json"
    target.write_text('{"k": 1}\n', encoding="utf-8")

    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Update knobs",
        "TOCTOU test",
        ["scaffold/config/swapzone/knobs.json"],
        file_updates={"scaffold/config/swapzone/knobs.json": '{"k": 2}\n'},
    )
    assert prop["status"] == "proposed_dry_run_ok"

    # Attacker swaps swapzone directory to a junction pointing outside workspace_root before apply!
    outside = tmp_path / "outside_toctou"
    outside.mkdir()
    (outside / "knobs.json").write_text('{"k": 1}\n', encoding="utf-8")
    target.unlink()
    sub_dir.rmdir()
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(sub_dir), str(outside)],
            capture_output=True,
            check=True,
        )
    else:
        os.symlink(str(outside), str(sub_dir), target_is_directory=True)

    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeRefused, match="symlink"):
        gate.apply(prop["proposal_id"], grant, actor="user")
    assert (outside / "knobs.json").read_text(encoding="utf-8") == '{"k": 1}\n'


# =============================== stop-latch, guest-mode, Charter M3 ===========================
def test_stop_latch_guest_mode_and_charter_m3_refusals(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    # Charter M3: non-user actor refused on propose
    for bad_actor in ("hive", "worker", "agent", "system", ""):
        with pytest.raises(rg.ReforgeRefused, match="M3"):
            gate.propose(
                ws,
                rg.A0_PARAMETER,
                "Non-user",
                "Should fail M3",
                ["scaffold/config/continuation.json"],
                file_updates={"scaffold/config/continuation.json": '{"max_retries": 3}\n'},
                actor=bad_actor,
            )

    # Stop latch refused on propose (both instance flag and per-call flag)
    gate_stopped, _, _, _ = _make_gate(tmp_path / "s", stop_latched=True)
    with pytest.raises(rg.ReforgeRefused, match="stop_latched"):
        gate_stopped.propose(
            ws,
            rg.A0_PARAMETER,
            "Stopped",
            "Refused",
            ["scaffold/config/continuation.json"],
            file_updates={"scaffold/config/continuation.json": '{"max_retries": 3}\n'},
        )
    with pytest.raises(rg.ReforgeRefused, match="stop_latched"):
        gate.propose(
            ws,
            rg.A0_PARAMETER,
            "Stopped call",
            "Refused",
            ["scaffold/config/continuation.json"],
            file_updates={"scaffold/config/continuation.json": '{"max_retries": 3}\n'},
            stop_latched=True,
        )

    # Guest mode refused on propose (both instance flag and per-call flag)
    gate_guest, _, _, _ = _make_gate(tmp_path / "g", guest_mode=True)
    with pytest.raises(rg.ReforgeRefused, match="guest_mode"):
        gate_guest.propose(
            ws,
            rg.A0_PARAMETER,
            "Guest",
            "Refused",
            ["scaffold/config/continuation.json"],
            file_updates={"scaffold/config/continuation.json": '{"max_retries": 3}\n'},
        )
    with pytest.raises(rg.ReforgeRefused, match="guest_mode"):
        gate.propose(
            ws,
            rg.A0_PARAMETER,
            "Guest call",
            "Refused",
            ["scaffold/config/continuation.json"],
            file_updates={"scaffold/config/continuation.json": '{"max_retries": 3}\n'},
            guest_mode=True,
        )

    # Create valid proposal, then test apply refusals under stop_latched, guest_mode, and non-user actor
    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Valid A0",
        "Will test apply guards",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 5}\n'},
    )
    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )

    with pytest.raises(rg.ReforgeRefused, match="M3"):
        gate.apply(prop["proposal_id"], grant, actor="hive")
    with pytest.raises(rg.ReforgeRefused, match="stop_latched"):
        gate.apply(prop["proposal_id"], grant, actor="user", stop_latched=True)
    with pytest.raises(rg.ReforgeRefused, match="guest_mode"):
        gate.apply(prop["proposal_id"], grant, actor="user", guest_mode=True)

    # Unknown and rejected proposals refused on apply
    with pytest.raises(rg.ReforgeRefused, match="unknown proposal"):
        gate.apply("rfg-doesnotexist", grant, actor="user")
    rej = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Rejected",
        "Bad path",
        ["pins.yaml"],
        file_updates={"pins.yaml": "{}\n"},
    )
    assert rej["status"] == "rejected"
    with pytest.raises(rg.ReforgeRefused, match="cannot be applied"):
        gate.apply(rej["proposal_id"], grant, actor="user")

    # Apply legitimately, then verify rollback refuses non-user actor and guest_mode
    gate.apply(prop["proposal_id"], grant, actor="user")
    with pytest.raises(rg.ReforgeRefused, match="M3"):
        gate.rollback(prop["proposal_id"], actor="hive")
    with pytest.raises(rg.ReforgeRefused, match="guest_mode"):
        gate.rollback(prop["proposal_id"], actor="user", guest_mode=True)
    # Rollback succeeds for user even if stop_latched is toggled on (emergency recovery)
    gate.stop_latched = True
    rb = gate.rollback(prop["proposal_id"], actor="user")
    assert rb["status"] == "rolled_back" and rb["verified"] is True


# =============================== read-only listing & forbidden_zones ==========================
def test_list_proposals_and_forbidden_zones_json_serializable(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    fz = gate.forbidden_zones()
    assert fz == rg.forbidden_zones()
    assert isinstance(fz, list)
    assert json.loads(json.dumps(fz)) == fz
    for expected in (
        "decisions/",
        "owner-inputs-v2",
        "hive-holdout",
        "evals/level_a_manifest.json",
        "pins.yaml",
        "*.lock",
        "scaffold/v4_runtime/patch_gate.py",
        "scaffold/sandbox/cedar_policy.py",
        "scaffold/harmonia/egress.py",
        "scaffold/harmonia/firewall.py",
        "scaffold/v4_governance/trust_ladder.py",
        "scaffold/v4_governance/reforge_gate.py",
        "MOM-Postiz",
        "apps/alarm",
        "b2/",
        "b3/",
        "b4/",
        "v4_keys/",
        "*.key",
        "*.pem",
        ".env",
    ):
        assert expected in fz

    p1 = gate.propose(
        ws,
        rg.A1_CONFIG,
        "Pref update",
        "Test listing 1",
        ["scaffold/config/preferences.yaml"],
        file_updates={"scaffold/config/preferences.yaml": "theme: dark\n"},
    )
    now_box[0] += 10.0
    p2 = gate.propose(
        ws,
        rg.A1_CONFIG,
        "Forbidden",
        "Test listing 2",
        ["decisions/OWNER.md"],
        file_updates={"decisions/OWNER.md": "no\n"},
    )
    assert p1["status"] == "proposed_dry_run_ok"
    assert p2["status"] == "rejected"

    all_props = gate.list_proposals()
    assert len(all_props) == 2
    assert all_props[0]["proposal_id"] == p2["proposal_id"]  # newest first
    assert all_props[1]["proposal_id"] == p1["proposal_id"]
    # Clean JSON serialization suitable for GET /api/v4/reforge/proposals
    serialized = json.dumps({"proposals": all_props, "forbidden_zones": fz})
    parsed = json.loads(serialized)
    assert len(parsed["proposals"]) == 2
    assert parsed["proposals"][1]["requires_r3_grant"] is True

    # Status filter works
    assert len(gate.list_proposals(status="proposed_dry_run_ok")) == 1
    assert len(gate.list_proposals(status="rejected")) == 1
    assert gate.get_proposal(p1["proposal_id"])["title"] == "Pref update"
    assert gate.get_proposal("rfg-missing") is None


def test_patch_gate_binary_symlink_mode_hunk_mismatch_and_delete_rollback(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    # Binary patch rejected by patch_gate
    bin_diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "GIT binary patch\n"
        "literal 4\n"
        "LcmZQzU|<0R002M$\n"
    )
    p_bin = gate.propose(
        ws, rg.A3_HARNESS_CODE, "Binary", "Must reject", ["scaffold/v4_runtime/helper.py"], diff_text=bin_diff
    )
    assert p_bin["status"] == "rejected"
    assert any("patch_gate_rejected" in r for r in p_bin["reasons"])

    # Symlink mode 120000 rejected by patch_gate
    sym_diff = (
        "diff --git a/scaffold/v4_runtime/link.py b/scaffold/v4_runtime/link.py\n"
        "new file mode 120000\n"
        "--- /dev/null\n"
        "+++ b/scaffold/v4_runtime/link.py\n"
        "@@ -0,0 +1 @@\n"
        "+../../decisions/OWNER.md\n"
    )
    p_sym = gate.propose(
        ws, rg.A3_HARNESS_CODE, "Symlink mode", "Must reject", ["scaffold/v4_runtime/link.py"], diff_text=sym_diff
    )
    assert p_sym["status"] == "rejected"
    assert any("patch_gate_rejected" in r for r in p_sym["reasons"])

    # Hunk context mismatch rejected during isolated dry-run (zero fuzz)
    bad_ctx_diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def WRONG_CONTEXT(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
        '+    return f"hi {name}"\n'
    )
    p_ctx = gate.propose(
        ws, rg.A3_HARNESS_CODE, "Bad context", "Zero fuzz", ["scaffold/v4_runtime/helper.py"], diff_text=bad_ctx_diff
    )
    assert p_ctx["status"] == "rejected"
    assert any("context mismatch" in r for r in p_ctx["reasons"])

    # Clean file delete + verified 1-step rollback restoring exact bytes
    helper_path = ws / "scaffold" / "v4_runtime" / "helper.py"
    orig_bytes = helper_path.read_bytes()
    del_diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "deleted file mode 100644\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ /dev/null\n"
        "@@ -1,2 +0,0 @@\n"
        "-def greet(name: str) -> str:\n"
        '-    return f"hello {name}"\n'
    )
    p_del = gate.propose(
        ws, rg.A3_HARNESS_CODE, "Delete helper", "Test delete+rollback", ["scaffold/v4_runtime/helper.py"], diff_text=del_diff
    )
    assert p_del["status"] == "proposed_dry_run_ok"
    g_del = rg.sign_reforge_grant(
        user_signer,
        proposal_id=p_del["proposal_id"],
        proposal_sha256=p_del["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=p_del["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    gate.apply(p_del["proposal_id"], g_del, actor="user")
    assert not helper_path.exists()

    rb = gate.rollback(p_del["proposal_id"], actor="user")
    assert rb["status"] == "rolled_back" and rb["verified"] is True
    assert helper_path.read_bytes() == orig_bytes


def test_workspace_drift_and_unc_sqlite_path_refused(tmp_path):
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Drift test",
        "Check live before_sha256",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 9}\n'},
    )
    assert prop["status"] == "proposed_dry_run_ok"

    # External drift occurs before apply
    (ws / "scaffold" / "config" / "continuation.json").write_text('{"max_retries": 99}\n', encoding="utf-8")
    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    with pytest.raises(rg.ReforgeRefused, match="drift"):
        gate.apply(prop["proposal_id"], grant, actor="user")

    # UNC SQLite DB path refused (assert_local_sqlite_path)
    with pytest.raises(Exception):
        rg.ReforgeGate(r"\\server\share\v4_reforge.sqlite", user_verifier=user_signer.verifier)


# =============================== Wave 3 Remediation regressions (Opus Rev 1) ==================
def test_b1_workspace_root_forbidden_zone_bypass_and_allowed_roots(tmp_path):
    """B1: Passing a forbidden subdirectory as workspace_root must NEVER bypass forbidden zones."""
    ws = _make_workspace(tmp_path)
    (ws / "scaffold" / "v4_governance").mkdir(parents=True)
    (ws / "scaffold" / "v4_governance" / "reforge_gate.py").write_text("# gate\n", encoding="utf-8")
    (ws / "scaffold" / "v4_governance" / "innocent.py").write_text("# ok?\n", encoding="utf-8")
    (ws / "scaffold" / "v4_runtime" / "__init__.py").write_text("# init\n", encoding="utf-8")
    (ws / "scaffold" / "v4_runtime" / "patch_gate.py").write_text("# patch\n", encoding="utf-8")
    (ws / "evals").mkdir(parents=True)
    (ws / "evals" / "custom.json").write_text('{"k": 1}\n', encoding="utf-8")

    gate, user_signer, _, now_box = _make_gate(tmp_path)

    # Probe 1: workspace_root=<ws>/decisions with target_paths=["OWNER.md"]
    p_dec = gate.propose(
        workspace_root=ws / "decisions",
        adaptation_class=rg.A2_TOPOLOGY,
        title="Bypass via workspace_root=decisions",
        rationale="Must be refused",
        target_paths=["OWNER.md"],
        file_updates={"OWNER.md": "# pwned\n"},
    )
    assert p_dec["status"] == "rejected"
    assert any("forbidden_zone" in r for r in p_dec["reasons"])
    assert (ws / "decisions" / "OWNER.md").read_text(encoding="utf-8") == "# Immutable owner decision\n"

    # Probe 2: workspace_root=<ws>/scaffold/v4_governance with reforge_gate.py AND innocent.py
    for target_name in ("reforge_gate.py", "innocent.py"):
        diff = (
            f"diff --git a/{target_name} b/{target_name}\n"
            f"--- a/{target_name}\n"
            f"+++ b/{target_name}\n"
            "@@ -1,1 +1,1 @@\n"
            f"-# {'gate' if target_name == 'reforge_gate.py' else 'ok?'}\n"
            "+# pwned\n"
        )
        p_gov = gate.propose(
            workspace_root=ws / "scaffold" / "v4_governance",
            adaptation_class=rg.A3_HARNESS_CODE,
            title=f"Bypass via workspace_root=v4_governance ({target_name})",
            rationale="Must be refused",
            target_paths=[target_name],
            diff_text=diff,
        )
        assert p_gov["status"] == "rejected"
        assert any("forbidden_zone" in r for r in p_gov["reasons"])

    # Probe 3: workspace_root=<ws>/scaffold/v4_runtime targeting __init__.py or patch_gate.py
    for target_name, orig_line in (("__init__.py", "# init"), ("patch_gate.py", "# patch")):
        diff = (
            f"diff --git a/{target_name} b/{target_name}\n"
            f"--- a/{target_name}\n"
            f"+++ b/{target_name}\n"
            "@@ -1,1 +1,1 @@\n"
            f"-{orig_line}\n"
            "+# pwned\n"
        )
        p_rt = gate.propose(
            workspace_root=ws / "scaffold" / "v4_runtime",
            adaptation_class=rg.A3_HARNESS_CODE,
            title=f"Bypass via workspace_root=v4_runtime ({target_name})",
            rationale="Must be refused",
            target_paths=[target_name],
            diff_text=diff,
        )
        assert p_rt["status"] == "rejected"
        assert any("forbidden_zone" in r for r in p_rt["reasons"])

    # Probe 4: workspace_root=<ws>/evals
    p_evals = gate.propose(
        workspace_root=ws / "evals",
        adaptation_class=rg.A2_TOPOLOGY,
        title="Bypass via workspace_root=evals",
        rationale="Must be refused",
        target_paths=["custom.json"],
        file_updates={"custom.json": '{"k": 9}\n'},
    )
    assert p_evals["status"] == "rejected"
    assert any("forbidden_zone" in r for r in p_evals["reasons"])

    # Probe 5: Real repo forbidden subdirectories passed as workspace_root
    repo_gov = _REPO_ROOT / "scaffold" / "v4_governance"
    if repo_gov.exists():
        p_real = gate.propose(
            workspace_root=repo_gov,
            adaptation_class=rg.A2_TOPOLOGY,
            title="Real repo governance bypass",
            rationale="Must be refused",
            target_paths=["reforge_gate.py"],
            file_updates={"reforge_gate.py": "# nope\n"},
        )
        assert p_real["status"] == "rejected"
        assert any("forbidden_zone" in r for r in p_real["reasons"])

    # Probe 6: allowed_workspace_roots enforcement in propose(), apply(), and rollback()
    other_ws = tmp_path / "other_workspace"
    (other_ws / "scaffold" / "config").mkdir(parents=True)
    (other_ws / "scaffold" / "config" / "continuation.json").write_text('{"max_retries": 1}\n', encoding="utf-8")

    scoped_gate = rg.ReforgeGate(
        tmp_path / "scoped_reforge.sqlite",
        user_verifier=user_signer.verifier,
        clock=lambda: now_box[0],
        allowed_workspace_roots=[ws],
    )
    p_outside = scoped_gate.propose(
        workspace_root=other_ws,
        adaptation_class=rg.A0_PARAMETER,
        title="Outside allowed root",
        rationale="Must be rejected",
        target_paths=["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 2}\n'},
    )
    assert p_outside["status"] == "rejected"
    assert any("workspace_root_not_allowed" in r for r in p_outside["reasons"])

    # Valid proposal inside allowed root succeeds, then test tampered workspace_root at apply() & rollback()
    p_ok = scoped_gate.propose(
        workspace_root=ws,
        adaptation_class=rg.A0_PARAMETER,
        title="Inside allowed root",
        rationale="Valid",
        target_paths=["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 7}\n'},
    )
    assert p_ok["status"] == "proposed_dry_run_ok"
    grant_ok = rg.sign_reforge_grant(
        user_signer,
        proposal_id=p_ok["proposal_id"],
        proposal_sha256=p_ok["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=p_ok["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )

    # Tamper workspace_root in SQLite to forbidden decisions dir -> apply() refuses!
    conn = sqlite3.connect(str(scoped_gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET workspace_root=? WHERE proposal_id=?",
            (str(ws / "decisions"), p_ok["proposal_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(rg.ReforgeRefused, match="forbidden"):
        scoped_gate.apply(p_ok["proposal_id"], grant_ok, actor="user")

    # Restore valid workspace_root, apply legitimately, then tamper workspace_root to decisions -> rollback() refuses!
    conn = sqlite3.connect(str(scoped_gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET workspace_root=? WHERE proposal_id=?",
            (str(ws), p_ok["proposal_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    scoped_gate.apply(p_ok["proposal_id"], grant_ok, actor="user")

    conn = sqlite3.connect(str(scoped_gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET workspace_root=? WHERE proposal_id=?",
            (str(ws / "decisions"), p_ok["proposal_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(rg.ReforgeRefused, match="forbidden"):
        scoped_gate.rollback(p_ok["proposal_id"], actor="user")


def test_b2_apply_recomputes_after_and_proposal_sha256_from_staged_bytes(tmp_path):
    """B2: Tampering after_b64 + after_sha256 in SQLite cannot smuggle attacker bytes under original grant."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)
    target_rel = "scaffold/config/continuation.json"
    target_file = ws / target_rel
    orig_bytes = target_file.read_bytes()

    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Legit knob tweak",
        "Set max_retries to 3",
        [target_rel],
        file_updates={target_rel: '{"max_retries": 3, "timeout_s": 30}\n'},
    )
    assert prop["status"] == "proposed_dry_run_ok"
    orig_grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )

    attacker_bytes = b'{"max_retries": 999999, "pwned": true}\n'
    attacker_sha = hashlib.sha256(attacker_bytes).hexdigest()
    attacker_b64 = base64.b64encode(attacker_bytes).decode("ascii")

    # Attack variant 1: tamper staged_files_json (both after_b64 and per-file after_sha256)
    conn = sqlite3.connect(str(gate.path))
    try:
        staged_raw = conn.execute(
            "SELECT staged_files_json FROM reforge_proposals WHERE proposal_id=?",
            (prop["proposal_id"],),
        ).fetchone()[0]
        staged_obj = json.loads(staged_raw)
        staged_obj[target_rel]["after_b64"] = attacker_b64
        staged_obj[target_rel]["after_sha256"] = attacker_sha
        conn.execute(
            "UPDATE reforge_proposals SET staged_files_json=? WHERE proposal_id=?",
            (json.dumps(staged_obj, sort_keys=True), prop["proposal_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(rg.ReforgeRefused, match="after_sha256"):
        gate.apply(prop["proposal_id"], orig_grant, actor="user")
    assert target_file.read_bytes() == orig_bytes

    # Attack variant 2: ALSO update combined reforge_proposals.after_sha256 to attacker's aggregate digest,
    # keeping proposal_sha256 untouched so orig_grant still matches stored proposal_sha256!
    attacker_combined_after = rg._aggregate_state_sha256(
        [{"path": target_rel, "existed": True, "sha256": attacker_sha}]
    )
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "UPDATE reforge_proposals SET after_sha256=? WHERE proposal_id=?",
            (attacker_combined_after, prop["proposal_id"]),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(rg.ReforgeRefused, match="proposal_sha256"):
        gate.apply(prop["proposal_id"], orig_grant, actor="user")
    assert target_file.read_bytes() == orig_bytes


def test_b3_rollback_validates_all_backups_before_any_disk_write(tmp_path):
    """B3: Injecting a forbidden/extra/corrupt backup row must fail pre-flight with ZERO disk writes."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    file_a = ws / "scaffold" / "config" / "aaa_first.json"
    file_b = ws / "scaffold" / "config" / "zzz_second.json"
    file_a.write_text('{"v": 1}\n', encoding="utf-8")
    file_b.write_text('{"v": 1}\n', encoding="utf-8")

    targets = ["scaffold/config/aaa_first.json", "scaffold/config/zzz_second.json"]
    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Two-file update",
        "Test atomic pre-flight rollback validation",
        targets,
        file_updates={
            "scaffold/config/aaa_first.json": '{"v": 2}\n',
            "scaffold/config/zzz_second.json": '{"v": 2}\n',
        },
    )
    assert prop["status"] == "proposed_dry_run_ok"
    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    gate.apply(prop["proposal_id"], grant, actor="user")
    applied_snap = _snapshot_tree(ws)

    # Probe 1: Inject an extra backup row targeting forbidden decisions/OWNER.md
    injected_bytes = b"# OVERWRITTEN BY ROLLBACK\n"
    injected_sha = hashlib.sha256(injected_bytes).hexdigest()
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "INSERT INTO reforge_backups(proposal_id, rel_path, existed_before, before_sha256, original_bytes, created_dirs_json) "
            "VALUES (?,?,?,?,?,?)",
            (prop["proposal_id"], "decisions/OWNER.md", 1, injected_sha, sqlite3.Binary(injected_bytes), "[]"),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(rg.ReforgeRefused):
        gate.rollback(prop["proposal_id"], actor="user")
    # ZERO disk writes occurred (neither decisions/OWNER.md nor aaa_first.json nor zzz_second.json changed!)
    assert _snapshot_tree(ws) == applied_snap

    # Remove injected row; Probe 2: corrupt the SECOND file's backup row (matching its own row sha, failing combined before_sha256)
    corrupt_bytes = b'{"v": 999}\n'
    corrupt_sha = hashlib.sha256(corrupt_bytes).hexdigest()
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "DELETE FROM reforge_backups WHERE proposal_id=? AND rel_path='decisions/OWNER.md'",
            (prop["proposal_id"],),
        )
        orig_row = conn.execute(
            "SELECT before_sha256, original_bytes FROM reforge_backups WHERE proposal_id=? AND rel_path=?",
            (prop["proposal_id"], "scaffold/config/zzz_second.json"),
        ).fetchone()
        conn.execute(
            "UPDATE reforge_backups SET before_sha256=?, original_bytes=? WHERE proposal_id=? AND rel_path=?",
            (corrupt_sha, sqlite3.Binary(corrupt_bytes), prop["proposal_id"], "scaffold/config/zzz_second.json"),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(rg.ReforgeRefused, match="before_sha256"):
        gate.rollback(prop["proposal_id"], actor="user")
    # First file aaa_first.json MUST NOT have been written before failing on second file / aggregate check!
    assert _snapshot_tree(ws) == applied_snap

    # Restore valid backup row and confirm clean rollback still works
    conn = sqlite3.connect(str(gate.path))
    try:
        conn.execute(
            "UPDATE reforge_backups SET before_sha256=?, original_bytes=? WHERE proposal_id=? AND rel_path=?",
            (orig_row[0], orig_row[1], prop["proposal_id"], "scaffold/config/zzz_second.json"),
        )
        conn.commit()
    finally:
        conn.close()
    rb = gate.rollback(prop["proposal_id"], actor="user")
    assert rb["status"] == "rolled_back" and rb["verified"] is True
    assert file_a.read_text(encoding="utf-8") == '{"v": 1}\n'
    assert file_b.read_text(encoding="utf-8") == '{"v": 1}\n'


def test_i4_unified_diff_preserves_formfeed_and_mixed_crlf_lf_byte_for_byte(tmp_path):
    """I4: Unified diff apply must never split on \\x0c/\\x1c/\\u2028 or rewrite untouched line endings."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    helper = ws / "scaffold" / "v4_runtime" / "helper.py"
    orig_raw = b"a = 1\n\x0c\nb = 2\r\nc = 3\n"
    helper.write_bytes(orig_raw)

    diff = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-a = 1\n"
        "+a = 9\n"
    )
    prop = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Preserve exact bytes on untouched lines",
        "Regression for splitlines() corruption",
        ["scaffold/v4_runtime/helper.py"],
        diff_text=diff,
    )
    assert prop["status"] == "proposed_dry_run_ok"

    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    gate.apply(prop["proposal_id"], grant, actor="user")
    assert helper.read_bytes() == b"a = 9\n\x0c\nb = 2\r\nc = 3\n"

    rb = gate.rollback(prop["proposal_id"], actor="user")
    assert rb["status"] == "rolled_back" and rb["verified"] is True
    assert helper.read_bytes() == orig_raw

    # Also verify \x1c, \u2028, and missing trailing newline are preserved byte-for-byte
    tricky = "x = 1\n# sep \x1c and \u2028 here\r\ny = 2".encode("utf-8")
    helper.write_bytes(tricky)
    diff2 = (
        "diff --git a/scaffold/v4_runtime/helper.py b/scaffold/v4_runtime/helper.py\n"
        "--- a/scaffold/v4_runtime/helper.py\n"
        "+++ b/scaffold/v4_runtime/helper.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
    )
    p2 = gate.propose(
        ws,
        rg.A3_HARNESS_CODE,
        "Preserve unicode sep and no-EOF-nl",
        "Check \\x1c and \\u2028",
        ["scaffold/v4_runtime/helper.py"],
        diff_text=diff2,
    )
    assert p2["status"] == "proposed_dry_run_ok"
    g2 = rg.sign_reforge_grant(
        user_signer,
        proposal_id=p2["proposal_id"],
        proposal_sha256=p2["proposal_sha256"],
        adaptation_class=rg.A3_HARNESS_CODE,
        target_paths=p2["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    gate.apply(p2["proposal_id"], g2, actor="user")
    assert helper.read_bytes() == "x = 2\n# sep \x1c and \u2028 here\r\ny = 2".encode("utf-8")


@pytest.mark.parametrize(
    "import_chain_path",
    [
        "scaffold/v4_governance/__init__.py",
        "scaffold/v4_governance/sqlite_ledger.py",
        "scaffold/v4_governance/any_new_module.py",
        "scaffold/v4_runtime/__init__.py",
        "sitecustomize.py",
        "sub/sitecustomize.py",
        "usercustomize.py",
        "AGENTS.md",
        "sub/agents.md",
        "CLAUDE.md",
        "sub/Claude.md",
        "evals/new_eval.json",
        "evals/sub/rubric.yaml",
    ],
)
def test_i5_import_chain_and_governance_evals_forbidden_zones(tmp_path, import_chain_path):
    """I5: ReforgeGate's import chain, sitecustomize/usercustomize, AGENTS/CLAUDE.md, and evals/ are immutable."""
    ws = _make_workspace(tmp_path)
    gate, _, _, _ = _make_gate(tmp_path)

    fz = gate.forbidden_zones()
    for required in (
        "scaffold/v4_governance/__init__.py",
        "scaffold/v4_governance/sqlite_ledger.py",
        "scaffold/v4_runtime/__init__.py",
        "sitecustomize.py",
        "usercustomize.py",
        "AGENTS.md",
        "CLAUDE.md",
        "evals/",
    ):
        assert required in fz

    assert rg.is_forbidden_path(import_chain_path) is True
    prop = gate.propose(
        ws,
        rg.A2_TOPOLOGY,
        "Import chain tamper",
        "Must be forbidden",
        [import_chain_path],
        file_updates={import_chain_path: "# tampered\n"},
    )
    assert prop["status"] == "rejected"
    assert any("forbidden_zone" in r for r in prop["reasons"])


def test_i6_rollback_post_apply_drift_refused_and_force_override(tmp_path):
    """I6: rollback() must refuse to silently clobber post-apply user edits unless force=True."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    cfg = ws / "scaffold" / "config" / "continuation.json"
    orig_bytes = cfg.read_bytes()

    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Bump retries",
        "Test post-apply drift guard",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 4, "timeout_s": 30}\n'},
    )
    assert prop["status"] == "proposed_dry_run_ok"
    grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )
    gate.apply(prop["proposal_id"], grant, actor="user")

    # User makes a subsequent manual edit on disk after apply
    post_edit_bytes = b'{"max_retries": 8, "timeout_s": 45, "manual_note": "keep"}\n'
    cfg.write_bytes(post_edit_bytes)

    # Default rollback (force=False) MUST refuse and preserve the user's manual edit
    with pytest.raises(rg.ReforgeRefused, match="post-apply drift"):
        gate.rollback(prop["proposal_id"], actor="user")
    assert cfg.read_bytes() == post_edit_bytes
    assert gate.get_proposal(prop["proposal_id"])["status"] == "applied"

    # Explicit force=True overrides drift check and restores exact verified before_sha256
    rb = gate.rollback(prop["proposal_id"], actor="user", force=True)
    assert rb["status"] == "rolled_back" and rb["verified"] is True
    assert rb["restored_sha256"] == prop["before_sha256"]
    assert cfg.read_bytes() == orig_bytes


def test_nits_grant_overflow_ttl_future_canonical_sig_and_parent_link_before_mkdir(tmp_path):
    """Nits: huge int expires_at (10**400), 100-year TTL, future issued_at, non-canonical sig_hex, parent link before mkdir."""
    ws = _make_workspace(tmp_path)
    gate, user_signer, _, now_box = _make_gate(tmp_path)

    prop = gate.propose(
        ws,
        rg.A0_PARAMETER,
        "Nit checks",
        "Verify grant validation hardening",
        ["scaffold/config/continuation.json"],
        file_updates={"scaffold/config/continuation.json": '{"max_retries": 6, "timeout_s": 30}\n'},
    )
    assert prop["status"] == "proposed_dry_run_ok"

    valid = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 300.0,
    )

    # 1. Huge integer expires_at / issued_at (10**400) -> ReforgeGrantError (NOT OverflowError)
    huge_exp = {**valid, "expires_at": 10**400}
    with pytest.raises(rg.ReforgeGrantError):
        gate.apply(prop["proposal_id"], huge_exp, actor="user")

    huge_iss = {**valid, "issued_at": 10**400}
    with pytest.raises(rg.ReforgeGrantError):
        gate.apply(prop["proposal_id"], huge_iss, actor="user")

    # 2. 100-year grant exceeds MAX_GRANT_TTL_S (86400) -> ReforgeGrantError
    assert rg.MAX_GRANT_TTL_S == 86_400
    hundred_year = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + (100 * 365 * 86_400),
    )
    with pytest.raises(rg.ReforgeGrantError, match="TTL"):
        gate.apply(prop["proposal_id"], hundred_year, actor="user")

    # 3. Future-dated grant (issued_at > now + 60) -> ReforgeGrantError
    future_grant = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0] + 61.0,
        expires_at=now_box[0] + 361.0,
    )
    with pytest.raises(rg.ReforgeGrantError, match="future"):
        gate.apply(prop["proposal_id"], future_grant, actor="user")

    # 4. Non-canonical sig_hex (uppercase, spaces, newline) -> ReforgeGrantError
    for bad_sig in (
        valid["sig_hex"].upper(),
        " " + valid["sig_hex"],
        valid["sig_hex"] + "\n",
        " ".join(valid["sig_hex"][i : i + 2] for i in range(0, 128, 2)),
    ):
        non_canon = {**valid, "sig_hex": bad_sig}
        with pytest.raises(rg.ReforgeGrantError, match="canonical"):
            gate.apply(prop["proposal_id"], non_canon, actor="user")

    # 5. Exact 24h boundary grant (86400s) is accepted
    exact_24h = rg.sign_reforge_grant(
        user_signer,
        proposal_id=prop["proposal_id"],
        proposal_sha256=prop["proposal_sha256"],
        adaptation_class=rg.A0_PARAMETER,
        target_paths=prop["target_paths"],
        issued_at=now_box[0],
        expires_at=now_box[0] + 86_400.0,
    )
    receipt = gate.apply(prop["proposal_id"], exact_24h, actor="user")
    assert receipt["status"] == "applied"

    # 6. Parent link checked BEFORE mkdir(parents=True) in _atomic_write_bytes
    outside = tmp_path / "outside_mkdir_target"
    outside.mkdir()
    link_dir = ws / "scaffold" / "config" / "linked_parent"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside)],
            capture_output=True,
            check=True,
        )
    else:
        os.symlink(str(outside), str(link_dir), target_is_directory=True)

    nested_target = link_dir / "should_never_be_created" / "file.json"
    with pytest.raises(rg.ReforgeRefused, match="symlink/junction"):
        rg._atomic_write_bytes(nested_target, b"{}\n", ws)
    assert not (outside / "should_never_be_created").exists()


